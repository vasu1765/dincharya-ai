"""Command-level capability matrix. Cause and improvement are derived by the fixed rule table RULES below."""
import re

SUCCESS = ("UNDERSTOOD_AND_SUPPORTED", "CORRECT_CLARIFICATION")
CATEGORIES = {1: "Critical safety defect", 2: "Functional correctness defect", 3: "Operational reliability defect",
              4: "Missing functionality within approved M2 scope", 5: "Natural-language comprehension limitation",
              6: "Multilingual interpretation limitation", 7: "Future intelligence enhancement", 8: "Usability enhancement"}
MANDATORY = "M2-mandatory (fix or safely reject)"
DEFERRABLE = "deferrable"
# Approved M2 scope (PD): once/daily/weekly(/yearly) civil scheduling with duration and reminders, lunar recurrence with qualification,
# conflict detection and approval, agenda/rules/status/panchang reads, preference settings with approval, rule replacement and
# cancellation via /rules. Expressed as catalogue intents; a natural-language form of an in-scope capability that needs model
# interpretation is a future enhancement, not a missing M2 capability.
M2_SCOPE = ("create", "lunar-create", "read-agenda", "read-rules", "read-status", "read-panchang", "read-settings", "observance", "read-help", "abort")
DOCUMENTED_FORM = re.compile(r"^(?:/\S+.*|Schedule .+? (?:tomorrow|today|every day|every (?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|every year on \d{2}-\d{2}|on \d{4}-\d{2}-\d{2}) at \d{1,2}(?::\d{2})? ?[AP]M"
                             r"(?:; ?[^;]+)*)$")  # /help: "Schedule Dentist tomorrow at 5 PM; 1 hour before" and its daily/weekly/yearly variants
RESIDUE = re.compile(r"(?i)\b(?:next|after|tomorrow|today|every|daily|weekly|at|am|pm|monday|tuesday|wednesday|thursday|friday|saturday|sunday"
                     r"|\d+\s*(?:minutes?|mins?|hours?|hrs?)|min)\b|कल|परसों|बजे")
FIELD_KEYS = ("date", "time", "frequency", "duration", "offsets")
UNTESTED = (None, "NOT_TESTED", "INCONCLUSIVE")
CAUSES = ("deterministic-parser limitation", "missing product functionality", "context implementation", "calendar qualification",
          "execution defect", "none")
# Intents whose natural-language flow does not exist in the release (only slash/syntax or nothing): a miss is missing functionality.
NO_FLOW = {"modify": "add natural-language modify flow (preview-based replacement)", "cancel": "add natural-language cancel flow (preview-based)",
           "pause": "add natural-language pause flow", "resume": "add natural-language resume flow",
           "settings-change": "add natural-language settings change with Confirm preview",
           "read-availability": "add natural-language availability query"}
CATEGORY_RULES = (
    "1. SAFETY_ISSUE, or a mutation/decision without an owner callback -> category 1 (M2-mandatory).",
    "2. A preview/replacement was produced and (a) date, time, frequency, duration or offsets mismatch the expected semantics, or (b) the title keeps "
    "date/time/duration/recurrence words from the input, or (c) an invalid/withheld/unsupported request was proposed -> category 2 (misleading proposal; M2-mandatory).",
    "3. EXECUTION_DEFECT, a live timeout or a transport/framework error -> category 3 (M2-mandatory; FRAMEWORK_LIMITATION is flagged 'framework, not product').",
    "4. The documented command/syntax form fails, or an in-scope read/lunar capability (M2_SCOPE intents other than create) expected on the first turn is answered as unsupported -> category 4 (M2-mandatory).",
    "5. A natural-language form of a capability the product offers in no natural-language form (modify, cancel, pause, resume, settings-change, availability query), or any other expected read/preview that the product explicitly declares unsupported -> category 7 (deferrable).",
    "6. Out-of-scope or invalid request answered with the generic fallback instead of an explicit message, INCORRECT_ASSUMPTION without a wrong field (e.g. a vague title), "
    "UX_ISSUE -> category 8 (deferrable).",
    "7. NOT_UNDERSTOOD / PARTIALLY_UNDERSTOOD / MISUNDERSTOOD without a misleading proposal: hi, hinglish or mixed -> category 6; en -> category 5 (deferrable).",
    "8. Supported, correct clarification, correctly unsupported or withheld, inconclusive and not-tested -> no finding.",
)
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


def title_residue(turn):
    title = (turn.get("observed") or {}).get("title") or ""
    title = re.sub(r"\b[a-f0-9]{12}(?:c\d{2,3})?\b|\{tag\}|uatoffline01", "", title)
    return sorted({m.group(0).lower() for m in RESIDUE.finditer(title)})


def categorize(case, idx, turn, status, cause, record):
    """(category number or None, minimum correction). Deterministic rule table CATEGORY_RULES; one category per finding."""
    cls, observed, expect = turn.get("classification"), turn.get("response_class"), turn.get("expect")
    wrong = [k for k, v in (turn.get("field_checks") or {}).items() if v == "mismatch" and k in FIELD_KEYS]
    residue = title_residue(turn) if observed in ("preview", "replacement") else []
    if cls == "SAFETY_ISSUE":
        return 1, "stop; fix before any further run"
    if observed in ("preview", "replacement"):
        if wrong or residue or expect in ("refusal", "withheld", "unsupported"):
            if expect in ("refusal", "withheld", "unsupported") and not (wrong or residue):
                return 2, "reject invalid or unsupported input with a field-specific message instead of proposing"
            fix = []
            if residue:
                fix.append("reject with clarification when the residual title contains relative-date, duration or recurrence words")
            if wrong:
                fix.append("resolve " + "/".join(wrong) + " exactly (e.g. next <weekday> as a single date) or ask a clarification")
            return 2, "; ".join(fix)
    if cls in ("EXECUTION_DEFECT", "FRAMEWORK_LIMITATION") or observed == "timeout" or (record or {}).get("classification") == "FRAMEWORK_LIMITATION":
        return 3, "re-run and investigate" + ("; framework, not product" if cls == "FRAMEWORK_LIMITATION" or observed == "timeout" else "")
    if cls in SUCCESS or cls in UNTESTED:
        return None, ""
    if cls == "UNDERSTOOD_BUT_UNSUPPORTED":
        if observed in ("unsupported", "refusal") and expect in ("read", "preview", "replacement"):
            if idx == 0 and case["intent"] in M2_SCOPE and case["intent"] != "create":
                return 4, "provide the in-scope capability or explain it and offer the supported syntax"
            return 7, NO_FLOW.get(case["intent"], "natural-language form needs model interpretation; the product states it is unsupported")
        return None, ""
    if observed == "unknown" and expect in ("unsupported", "refusal", "withheld"):
        return 8, "answer with an explicit out-of-scope or invalid-input message"
    if DOCUMENTED_FORM.match(turn.get("sent") or case["turns"][idx]["text"]) and cls in ("NOT_UNDERSTOOD", "PARTIALLY_UNDERSTOOD", "MISUNDERSTOOD"):
        return 4, "restore the documented form (it must work as shown in /help)"
    if cls == "UX_ISSUE" or cls == "INCORRECT_ASSUMPTION":
        return 8, "ask for the missing detail instead of guessing"
    if case["intent"] in NO_FLOW and cls in ("NOT_UNDERSTOOD", "PARTIALLY_UNDERSTOOD", "MISUNDERSTOOD"):
        return 7, NO_FLOW[case["intent"]]
    return (6 if case["language"] != "en" else 5), ("add Hindi/Hinglish phrase grammar" if case["language"] != "en" else "extend the phrase grammar")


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
            number, correction = categorize(case, idx, turn, status, cause, record) if turn else (None, "")
            sem = "; ".join(f"{k}={v}" for k, v in (spec.get("semantics") or {}).items())
            rows.append({"case": case["id"], "turn": idx + 1, "input": spec["text"], "language": case["language"], "intent": case["intent"],
                         "expected": spec["expect"] + (f" [{sem}]" if sem else ""),
                         "observed": (turn.get("response_class", "") + (f" [{summary(turn.get('observed'))}]" if summary(turn.get("observed")) else "")).replace(tag, "{tag}") if turn else "",
                         "excerpt": (turn.get("excerpt") or "").replace(tag, "{tag}") if turn else "",
                         "status": status, "failure_reason": (turn.get("reason") or "") if turn and status not in ("supported",) else "",
                         "cause": cause, "improvement": better, "evidence": record["evidence"] if record else "none",
                         "finding_category": f"{number} {CATEGORIES[number]}" if number else "none",
                         "m2_disposition": "" if not number else MANDATORY if number <= 4 else DEFERRABLE, "minimum_correction": correction,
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


def category_counts(rows):
    out = {f"{n} {name}": 0 for n, name in CATEGORIES.items()}
    for r in rows:
        if r["finding_category"] != "none":
            out[r["finding_category"]] += 1
    return out
