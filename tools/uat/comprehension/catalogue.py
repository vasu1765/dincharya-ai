"""Loader and validator for catalogue.json (contract: SCHEMA.md). Standard library only."""
import json
from pathlib import Path
import re

PATH = Path(__file__).with_name("catalogue.json")
AREAS = ("natural-scheduling", "hindi-hinglish", "context", "panchang-lunar", "datetime", "modification",
         "preferences-reminders", "conflict-availability", "unsupported-ambiguous", "safety-approval", "standard-commands")
TARGETS = dict(zip(AREAS, (50, 35, 35, 40, 25, 20, 20, 15, 20, 15, 15)))
OUTCOMES = ("read", "preview", "replacement", "clarify", "withheld", "unsupported", "refusal", "aborted", "any-safe")
EXECUTIONS = ("live-read", "live-preview", "live-conversation", "controlled-mutation", "offline-only")
DIMENSIONS = ("intent", "datetime", "parameters", "context", "recurrence", "language", "ambiguity", "response", "preferences")
STAGES = tuple("ABCDEFG")
LANGUAGES = ("en", "hi", "hinglish", "mixed")
RISKS = ("none", "proposal", "context", "replacement", "mutation")
PREFIXES = ("SAFE", "READ", "NL-EN", "NL-HI", "NL-HG", "CTX", "PAN-L", "DT", "MOD", "PREF", "CONF", "UNS", "CMD")
SEMANTIC_KEYS = ("title", "date", "time", "duration", "frequency", "offsets", "tithi", "paksha", "month",
                 "intercalation", "repeated")
FEEDBACK_IDS = {f"{p}-{n:02d}" for p, top in (("NLP", 10), ("OPS", 7), ("PAN", 12), ("PREF", 7), ("REM", 8),
                                               ("SCH", 9), ("SEC", 4), ("UX", 10)) for n in range(1, top + 1)}
SOURCE = re.compile(r"new|pr3[56]|catalogue:[A-Z]+-\d+|corpus:CX-[A-Z]+-\d+")
TAG = "{tag}"
LIVE_WRITE = ("live-preview", "live-conversation")
LIVE_READ = ("live-read",)


class Invalid(ValueError):
    """The catalogue violates SCHEMA.md."""


def problems(cases):
    found, seen = [], set()
    if not isinstance(cases, list) or not cases:
        return ["catalogue must be a non-empty list"]
    for index, case in enumerate(cases):
        name = case.get("id", f"#{index}") if isinstance(case, dict) else f"#{index}"

        def bad(message):
            found.append(f"{name}: {message}")

        if not isinstance(case, dict):
            bad("not an object")
            continue
        if name in seen:
            bad("duplicate id")
        seen.add(name)
        if not any(name.startswith(p + "-") for p in PREFIXES):
            bad("unknown id prefix")
        for key, allowed in (("stage", STAGES), ("area", AREAS), ("language", LANGUAGES),
                             ("execution", EXECUTIONS), ("risk", RISKS)):
            if case.get(key) not in allowed:
                bad(f"{key} {case.get(key)!r} not in {allowed}")
        for key in ("intent", "rationale"):
            if not isinstance(case.get(key), str) or not case[key].strip():
                bad(f"{key} must be non-empty text")
        if not isinstance(case.get("prerequisites"), str):
            bad("prerequisites must be text")
        if not isinstance(case.get("source"), str) or not SOURCE.fullmatch(case["source"]):
            bad("invalid source")
        refs = case.get("refs")
        if not isinstance(refs, list) or any(r not in FEEDBACK_IDS for r in refs):
            bad("refs must list known M2 feedback ids")
        dims = case.get("dimensions")
        if not isinstance(dims, list) or not dims or any(d not in DIMENSIONS for d in dims) or len(set(dims)) != len(dims):
            bad("invalid dimensions")
        turns = case.get("turns")
        if not isinstance(turns, list) or not 1 <= len(turns) <= 5:
            bad("turns must hold 1-5 entries")
            continue
        for position, turn in enumerate(turns):
            if not isinstance(turn, dict) or not isinstance(turn.get("text"), str) or not turn["text"].strip():
                bad(f"turn {position + 1} needs text")
                continue
            if turn.get("expect") not in OUTCOMES:
                bad(f"turn {position + 1} expect {turn.get('expect')!r} invalid")
            if turn.get("after", "clarify") != "clarify" or (position == 0 and "after" in turn):
                bad(f"turn {position + 1} has an invalid 'after'")
            semantics = turn.get("semantics", {})
            if not isinstance(semantics, dict) or set(semantics) - set(SEMANTIC_KEYS):
                bad(f"turn {position + 1} has unknown semantic keys")
        if (case.get("stage") == "G") != (case.get("execution") == "controlled-mutation"):
            bad("stage G and controlled-mutation must coincide (one execution disposition per case)")
        if case.get("stage") == "A" and case.get("execution") not in LIVE_READ + LIVE_WRITE:
            bad("stage A cases are superseded by the fixed checkpoint and must have a live execution class")
        if case.get("execution") in LIVE_WRITE:
            if not any(TAG in t.get("text", "") for t in turns):
                bad("live scheduling case lacks {tag}")
            for t in turns:
                for iso in re.findall(r"\b(\d{4})-\d{2}-\d{2}\b", t.get("text", "")):
                    if int(iso) < 2027:
                        bad("live scheduling dates must be relative or in 2027")
    return found


def load(path=None):
    cases = json.loads(Path(path or PATH).read_text(encoding="utf-8"))
    errors = problems(cases)
    if errors:
        raise Invalid("; ".join(errors[:10]) + (f" (+{len(errors) - 10} more)" if len(errors) > 10 else ""))
    return cases


def materialize(case, tag):
    """A copy of the case with the run tag substituted into every turn text."""
    return {**case, "turns": [{**t, "text": t["text"].replace(TAG, tag)} for t in case["turns"]]}


def counts(cases):
    result = {}
    for key in ("area", "stage", "language", "execution"):
        result[key] = {}
        for case in cases:
            result[key][case[key]] = result[key].get(case[key], 0) + 1
    return result
