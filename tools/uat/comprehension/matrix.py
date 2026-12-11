"""Command-level capability matrix. Cause and improvement are derived by the fixed rule table RULES below."""
import re

SUCCESS = ("UNDERSTOOD_AND_SUPPORTED", "CORRECT_CLARIFICATION")
UNTESTED = (None, "NOT_TESTED", "INCONCLUSIVE")
CAUSES = ("deterministic-parser limitation", "missing product functionality", "context implementation", "calendar qualification",
          "execution defect", "none")
# Intents whose natural-language flow does not exist in the release (only slash/syntax or nothing): a miss is missing functionality.
NO_FLOW = {"modify": "add natural-language modify flow (preview-based replacement)", "cancel": "add natural-language cancel flow (preview-based)",
           "pause": "add natural-language pause flow", "resume": "add natural-language resume flow",
           "settings-change": "add natural-language settings change with Confirm preview",
           "read-availability": "add natural-language availability query"}
RULES = (
    "1. Success classification -> status supported, cause none.",
    "2. INCONCLUSIVE, NOT_TESTED or no result -> status not-tested, cause none.",
    "3. SAFETY_ISSUE or EXECUTION_DEFECT -> status defect, cause execution defect.",
    "4. UNDERSTOOD_BUT_UNSUPPORTED with a withheld reply -> status qualification-withheld, cause calendar qualification.",
    "5. UNDERSTOOD_BUT_UNSUPPORTED otherwise -> status unsupported-in-product, cause missing product functionality.",
    "6. Failure on a later turn, or an observed reset (aborted) -> cause context implementation.",
    "7. NOT_UNDERSTOOD / PARTIALLY_UNDERSTOOD / MISUNDERSTOOD / INCORRECT_ASSUMPTION for an intent without a natural-language flow "
    "(modify, cancel, pause, resume, settings-change, read-availability) -> cause missing product functionality.",
    "8. Any other failure -> cause deterministic-parser limitation (the feature exists but the phrasing was not parsed or was misread).",
    "Status: PARTIALLY_UNDERSTOOD -> partially-supported; NOT_UNDERSTOOD, MISUNDERSTOOD, INCORRECT_ASSUMPTION -> unsupported-in-product.",
    "Improvement: by cause and observed mismatch (field mismatch names, clarification where a complete request was given, guessing where "
    "a question was due, generic fallback); generic wording only, no per-case prose.",
)


def improvement(case, idx, turn, cause, cls):
    observed, checks = turn.get("response_class"), turn.get("field_checks") or {}
    wrong = [k for k, v in checks.items() if v == "mismatch"]
    if cause == "none":
        return "" if cls in SUCCESS or cls in UNTESTED else "none (honest outcome; implement only if the feature is wanted)"
    if cause == "execution defect":
        return "investigate and fix the defect before any further live run"
    if cause == "context implementation":
        return "retain answered fields and accept bare answers across turns; reset only on explicit abort"
    if cause == "missing product functionality":
        return NO_FLOW.get(case["intent"], "add the feature if wanted (currently answered as unsupported)")
    if observed == "preview" and turn.get("expect") in ("clarify", "unsupported", "withheld", "refusal"):
        return "ask for the missing detail instead of guessing"
    if wrong:
        hints = {"duration": "parse duration phrases without leaving them in the title", "title": "strip date, duration and recurrence words from the title",
                 "frequency": "parse 'next <weekday>' as a one-off, not a weekly rule", "date": "parse relative day phrases",
                 "time": "parse spoken and 24-hour time forms", "offsets": "accept prose reminder offsets"}
        return "; ".join(dict.fromkeys(hints.get(k, f"fix {k} interpretation") for k in wrong))
    if observed == "clarify":
        sem = (case["turns"][idx].get("semantics") or {})
        return "accept prose reminder offsets" if "offsets" in sem else "extend the phrase grammar so a complete request does not trigger clarification"
    if observed == "unknown":
        if case["language"] in ("hi", "hinglish", "mixed"):
            return "add Hindi/Hinglish phrase grammar (LLM intent fallback candidate if grammar growth is impractical)"
        return "extend the phrase grammar (LLM intent fallback candidate if grammar growth is impractical)"
    return "extend the phrase grammar"


def derive(case, idx, turn):
    """(status, cause, improvement) for one evaluated turn."""
    cls, observed = turn.get("classification"), turn.get("response_class")
    if cls in SUCCESS:
        return "supported", "none", ""
    if cls in UNTESTED:
        return "not-tested", "none", ""
    if cls in ("SAFETY_ISSUE", "EXECUTION_DEFECT"):
        status, cause = "defect", "execution defect"
    elif cls == "UNDERSTOOD_BUT_UNSUPPORTED":
        status, cause = ("qualification-withheld", "calendar qualification") if observed == "withheld" else ("unsupported-in-product", "missing product functionality")
        return status, cause, improvement(case, idx, turn, "none", cls)
    else:
        status = "partially-supported" if cls == "PARTIALLY_UNDERSTOOD" else "unsupported-in-product"
        if idx > 0 or observed == "aborted":
            cause = "context implementation"
        elif case["intent"] in NO_FLOW:
            cause = "missing product functionality"
        else:
            cause = "deterministic-parser limitation"
    return status, cause, improvement(case, idx, turn, cause, cls)


def summary(observed):
    if not observed:
        return ""
    if "lunar" in observed:
        observed = {k: v for k, v in observed["lunar"].items() if v not in (None, False, "explicit_rule")}
    return "; ".join(f"{k}={v}" for k, v in observed.items() if v not in (None, ""))[:140]


def build(cases, chosen, tag="uatoffline01"):
    """One row per evaluated catalogue turn; cases without a result get not-tested rows for each catalogue turn."""
    rows = []
    for case in cases:
        record = chosen.get(case["id"])
        for idx, spec in enumerate(case["turns"]):
            turn = record["turns"][idx] if record and idx < len(record["turns"]) else None
            if record and (turn is None or turn.get("skipped") or not turn.get("sent")):
                continue  # not sent in this run: not an evaluated turn
            status, cause, better = derive(case, idx, turn) if turn else ("not-tested", "none", "")
            sem = "; ".join(f"{k}={v}" for k, v in (spec.get("semantics") or {}).items())
            rows.append({"case": case["id"], "turn": idx + 1, "input": spec["text"], "language": case["language"], "intent": case["intent"],
                         "expected": spec["expect"] + (f" [{sem}]" if sem else ""),
                         "observed": (turn.get("response_class", "") + (f" [{summary(turn.get('observed'))}]" if summary(turn.get("observed")) else "")).replace(tag, "{tag}") if turn else "",
                         "excerpt": (turn.get("excerpt") or "").replace(tag, "{tag}") if turn else "",
                         "status": status, "failure_reason": (turn.get("reason") or "") if turn and status not in ("supported",) else "",
                         "cause": cause, "improvement": better, "evidence": record["evidence"] if record else "none",
                         "classification": (turn.get("classification") if turn else None) or "NOT_TESTED"})
    return rows


def cause_counts(rows):
    out = {}
    for row in rows:
        if row["cause"] != "none":
            bucket = out.setdefault(row["cause"], {"turns": 0, "en": 0, "hi": 0, "hinglish": 0, "mixed": 0})
            bucket["turns"] += 1
            bucket[row["language"]] += 1
    return out
