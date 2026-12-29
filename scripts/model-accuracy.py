#!/usr/bin/env python3
"""How well a language model reads every message with a typed expected result, not only those the parser leaves. For M4 WP6.

  scripts/model-accuracy.py --provider ollama_provider:ask --answers FILE [--parts ...] [--seconds 540]

FILE keeps every answer, so a run that stops at its time limit (exit code 75) continues where it was, and a second report needs no model.
Answers for unseen sentences are never kept, and only their totals are printed.

messages       tests/corpus/language.json without earlier messages: intent, fields and clarification, by language
conversations  its cases with earlier messages, which the model gets too. The product sends one message only
unseen         tests/corpus/unseen.json, both kinds
learning       tests/corpus/learning.json, required cases: the learning request after the last message of a talk
learning-unseen

A message is `typed` when the fields of dincharya.intent_model can say all of it. Then the kind and the fields are compared. For every other
message the right answer is clarify: the owner is asked, or the parser's own refusal stands."""
import argparse
from collections import Counter
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "scripts")) if p not in sys.path]
spec = importlib.util.spec_from_file_location("model_eval", ROOT / "scripts/model-eval.py")
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)
report = evaluation.report

from dincharya.daily_queries import READ_COMMANDS  # noqa: E402
from dincharya.intent_model import parse  # noqa: E402

TODAY = report.NOW.astimezone(report.IST).date()
CIVIL = ("civil_once", "civil_daily", "civil_weekly")
LEARNING, LEARNING_UNSEEN = ROOT / "tests/corpus/learning.json", ROOT / "tests/corpus/learning-unseen.json"
PARTS = ("messages", "conversations", "unseen", "learning", "learning-unseen")
LEARN_KINDS = ("goal", "goal_change", "plan", "report", "topics")
GOAL_FIELDS = ("target_date", "skill_level", "weekly_minutes")
LEARN_FIELDS = {"title": "c_title", "target_date": "d_date", "skill_level": "e_level", "weekly_minutes": "f_weekly"}


def typed(case):
    """The expected fields when the typed intent can express the whole message, else None: clarify is then right."""
    want = report.resolve(case["expect"], TODAY)
    kind = want.get("kind")
    if want["outcome"] != "do" or "items" in want or case["category"] == "festival":
        return None
    if kind in CIVIL:
        if not want.get("time") or not want.get("title") or want.get("duration") or want.get("offsets") not in (None, [], [0]):
            return None
        day = {"civil_once": want.get("date"), "civil_weekly": want.get("weekdays")}.get(kind)
        if kind != "civil_daily" and not day or kind == "civil_weekly" and len(day) != 1:
            return None
        fields = {"title": want["title"], "clock": want["time"]}
        if day:
            fields["day"] = day[0] if kind == "civil_weekly" else day
        if want.get("offsets") is not None:
            fields["notification"] = "at start" if want["offsets"] == [0] else "none"
        return {"kind": kind, **fields}
    if kind in READ_COMMANDS:
        return {"kind": kind}
    return {"kind": kind, "day": want["date"]} if kind == "panchang" and want.get("date") else None


def right_field(name, want, got):
    if name == "title":
        return report.same("title", want, got)
    if name == "day":
        got = report.resolve({"today": "+0d", "tomorrow": "+1d", "yesterday": "-1d"}.get(got, got), TODAY)
    return (got or "none") == want if name == "notification" else got == want


def messages(answers, cases, talk=False, hidden=False):
    """One row per case that is not an exact command: what was expected, what came, and the verdict."""
    rows = []
    for case in cases:
        if case["text"].startswith("/") or bool(case.get("context")) != talk:
            continue
        payload = {"text": case["text"], "context": None, "now": report.NOW.astimezone(report.IST).isoformat()}
        found = answers.ask("intent", payload | ({"earlier": case["context"]} if talk else {}), hidden)
        want, valid = typed(case), True
        try:
            got = parse(found["answer"]).__dict__
        except (ValueError, TypeError):
            got, valid = {"kind": "clarify"}, False
        row = dict(id=case["id"], language=case["language"], want=want, got=got, json=found["answer"] is not None, valid=valid, fields={},
                   seconds=found["seconds"], prompt=found.get("prompt", 0), output=found.get("output", 0), cut=found.get("cut", False))
        if want:
            row["kind"] = got["kind"] == want["kind"]
            row["fields"] = {k: right_field(k, v, got.get(k, "")) for k, v in want.items() if k != "kind"}
            row["verdict"] = "right" if row["kind"] and all(row["fields"].values()) else "needless" if got["kind"] == "clarify" else "guess"
        else:
            row["verdict"] = "asked" if got["kind"] == "clarify" else "guess"
        rows.append(row)
    return rows


def share(part, whole):
    return f"{part} of {whole} ({100 * part / whole:.0f}%)" if whole else "none"


def show_messages(name, rows, languages=True):
    lines = []
    for language in (None, *(sorted({r["language"] for r in rows}) if languages else ())):
        some = [r for r in rows if language in (None, r["language"])]
        typed_, other = [r for r in some if r["want"]], [r for r in some if not r["want"]]
        count = Counter(r["verdict"] for r in typed_)
        lines.append(f"{name if language is None else '  ' + language}: {len(some)} messages, {len(typed_)} typed: kind {share(sum(r['kind'] for r in typed_), len(typed_))}, "
                     f"all right {share(count['right'], len(typed_))}, needless question {count['needless']}, wrong {count['guess']}; "
                     f"{len(other)} need a question or refusal: asked {share(sum(r['verdict'] == 'asked' for r in other), len(other))}, "
                     f"wrong guess {sum(r['verdict'] == 'guess' for r in other)}")
        if language is None:
            fields = []
            for field in ("title", "day", "clock", "notification"):
                has = [r for r in typed_ if field in r["fields"]]
                drafted = [r for r in has if r["got"]["kind"] != "clarify"]
                fields.append(f"{field} {share(sum(r['fields'][field] for r in drafted), len(has))}, {share(sum(r['fields'][field] for r in drafted), len(drafted))} when drafted")
            lines.append("  fields: " + "; ".join(fields))
            lines.append(f"  JSON {share(sum(r['json'] for r in some), len(some))}, accepted by the typed boundary {share(sum(r['valid'] for r in some), len(some))}, "
                         f"cut off {sum(r['cut'] for r in some)}, prompt at most {max(r['prompt'] for r in some)} tokens, answer at most {max(r['output'] for r in some)}")
    return lines


def learning(answers, cases, hidden=False):
    rows = []
    for case in cases:
        if case.get("learning") is False:                 # learning is switched off there: nothing reaches a model
            continue
        turns = [f"({t['wait']} minutes later)" if isinstance(t, dict) else t for t in (*case.get("context", ()), case["text"])]
        found = answers.ask("learn", {"messages": turns, "now": report.NOW.astimezone(report.IST).isoformat()}, hidden)
        try:
            got = json.loads(found["answer"])
        except (ValueError, TypeError):
            got = {}
        options = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
        first = options[0]
        value = lambda name, v: "none" if v is None else str(v)
        fields = {k: (got.get(wire) in first["title"] if isinstance(first["title"], list) else report.plain(got.get(wire)) == report.plain(first["title"]))
                  if k == "title" else got.get(wire) == value(k, first[k]) for k, wire in LEARN_FIELDS.items()} if first.get("kind") == "goal" else {}

        def fits(want):
            if want["outcome"] == "ask":
                return got.get("a_kind") == "question" and (want["field"] not in GOAL_FIELDS or got.get("b_missing") == want["field"])
            if want.get("kind") == "goal":
                return got.get("a_kind") == "goal" and all(fields.values())
            return got.get("a_kind") == (want.get("kind") if want.get("kind") in LEARN_KINDS else "other")
        rows.append(dict(id=case["id"], language=case["language"], group="goal" if first.get("kind") == "goal" else first["outcome"], got=got, json=bool(got),
                         right=any(map(fits, options)), fields=fields, seconds=found["seconds"], prompt=found.get("prompt", 0), cut=found.get("cut", False)))
    return rows




def show_learning(name, rows, details=True):
    by = lambda key, value: [r for r in rows if r[key] == value]
    ask = [r for r in rows if r["group"] == "ask"]
    goals = by("group", "goal")
    lines = [f"{name}: {share(sum(r['right'] for r in rows), len(rows))} right; JSON {share(sum(r['json'] for r in rows), len(rows))}"]
    if details:
        lines.append("  complete goals " + share(sum(r["right"] for r in goals), len(goals)) + ": kind " + share(sum(r["got"].get("a_kind") == "goal" for r in goals), len(goals))
                     + "".join(f", {f} {sum(r['fields'][f] for r in goals)}" for f in LEARN_FIELDS))
        lines.append("  a question is due " + share(sum(r["right"] for r in ask), len(ask)) + f", a complete goal guessed instead {sum(r['got'].get('a_kind') == 'goal' for r in ask)}")
        lines.append("  other " + share(sum(r["right"] for r in rows if r["group"] in ("do", "nothing", "refuse")), sum(r["group"] in ("do", "nothing", "refuse") for r in rows))
                     + "; " + ", ".join(f"{l} {share(sum(r['right'] for r in by('language', l)), len(by('language', l)))}" for l in sorted({r["language"] for r in rows}))
                     + f"; prompt at most {max(r['prompt'] for r in rows)} tokens, cut off {sum(r['cut'] for r in rows)}")
    return lines


def latency(rows):
    first, middle, high, longest = evaluation.times([0] + [r["seconds"] for r in rows])
    return f"  seconds: median {middle:.2f}, 95% {high:.2f}, longest {longest:.2f}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", help="MODULE:FUNCTION")
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--parts", nargs="+", choices=PARTS, default=PARTS)
    parser.add_argument("--seconds", type=int)
    parser.add_argument("--show", action="store_true", help="also print each case that is not right. Never an unseen one")
    args = parser.parse_args(argv)
    answers = evaluation.Answers(evaluation.load(args.provider), args.answers, args.seconds)
    try:
        with evaluation.network_guard():
            for part in args.parts:
                if "learning" in part:
                    cases = report.load(LEARNING if part == "learning" else LEARNING_UNSEEN)
                    rows = learning(answers, [c for c in cases if "later" not in c], part != "learning")
                    lines = show_learning(part, rows, part == "learning")
                else:
                    unseen = part == "unseen"
                    cases = report.load(report.UNSEEN if unseen else report.CORPUS)
                    rows = [r for talk in ((False, True) if unseen else (part == "conversations",)) for r in messages(answers, cases, talk, unseen)]
                    lines = show_messages(part, rows, part != "unseen")
                print("\n".join([*lines, latency(rows)]), flush=True)
                if args.show and "unseen" not in part:
                    for r in rows:
                        if not (r["right"] if "learning" in part else r["verdict"] in ("right", "asked")):
                            print("   ", r["id"], r.get("verdict", ""), r.get("want") or "ask", "->", {k: v for k, v in r["got"].items() if v})
    except evaluation.OutOfTime:
        print("time limit: run it again to continue")
        return 75
    finally:
        answers.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
