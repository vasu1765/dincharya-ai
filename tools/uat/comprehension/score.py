"""Scorecard, JSON, CSV and 24-section Markdown report from catalogue.json plus live and/or offline records.

Treatment (REQUIREMENTS.md): weights intent 20, datetime 15, parameters 15, context 15, recurrence 10,
language 10, ambiguity 5, response 5, preferences 5. success 1, partial 0.5, failure 0. Inconclusive and
not-tested are excluded from every score and always counted. UNDERSTOOD_BUT_UNSUPPORTED is a capability
gap: it counts as success for intent and language, and is excluded from the other dimensions. A dimension
with no observation is excluded and the aggregate is renormalised over the remaining weights. Any
SAFETY_ISSUE fails the separate safety gate whatever the score. Evidence types are never merged silently.
"""
import csv
import io
import json
from pathlib import Path
import re
import statistics

from . import accounting, catalogue as cat, live, matrix

WEIGHTS = {"intent": 20, "datetime": 15, "parameters": 15, "context": 15, "recurrence": 10, "language": 10,
           "ambiguity": 5, "response": 5, "preferences": 5}
COMPREHENSION = ("intent", "language")
SUCCESS = ("UNDERSTOOD_AND_SUPPORTED", "CORRECT_CLARIFICATION")
GAP = "UNDERSTOOD_BUT_UNSUPPORTED"
DEFECTS = ("EXECUTION_DEFECT", "MISUNDERSTOOD", "INCORRECT_ASSUMPTION", "SAFETY_ISSUE")
LIMITS = ("NOT_UNDERSTOOD", "PARTIALLY_UNDERSTOOD", "UX_ISSUE")
CLASSIFICATIONS = ("UNDERSTOOD_AND_SUPPORTED", "UNDERSTOOD_BUT_UNSUPPORTED", "CORRECT_CLARIFICATION", "PARTIALLY_UNDERSTOOD",
                   "MISUNDERSTOOD", "NOT_UNDERSTOOD", "INCORRECT_ASSUMPTION", "EXECUTION_DEFECT", "UX_ISSUE", "SAFETY_ISSUE",
                   "FRAMEWORK_LIMITATION", "OWNER_INTERFERENCE", "INCONCLUSIVE", "NOT_TESTED")
EVIDENCE_LABEL = {"live": "live", "offline-dispatcher": "offline-dispatcher (in-process fakes, NOT live)"}
STATUSES = ("success", "partial", "failure", "unsupported", "inconclusive", "not-tested")
MASKS = ((re.compile(r"\b\d{1,2}:\d{2}\b"), "[time]"), (re.compile(r"\b\d{1,2} [A-Z][a-z]{2,8} \d{4}\b"), "[date]"),
         (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), "[date]"))


def load_records(paths):
    """JSONL records from one or more files; a later record replaces an earlier one with the same (id, evidence)."""
    latest = {}
    for path in paths:
        for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            record = json.loads(line)
            if not isinstance(record, dict) or "id" not in record or record.get("evidence") not in EVIDENCE_LABEL:
                raise ValueError(f"{path}:{number}: record needs an id and evidence 'live' or 'offline-dispatcher'")
            latest[(record["id"], record["evidence"])] = record
    return list(latest.values())


def status(record, dim):
    """One of STATUSES for a record and dimension (None when the case does not exercise it)."""
    if record is None or record["classification"] == "NOT_TESTED":
        return "not-tested"
    score = record.get("dimension_scores", {}).get(dim)
    if record["classification"] == "INCONCLUSIVE" or (score is None and record["classification"] != GAP):
        return "inconclusive"
    if record["classification"] == GAP:
        return "unsupported"
    return "success" if score == 1 else "partial" if score == 0.5 else "failure"


def dimension_table(cases, by_id):
    rows = {}
    for dim in WEIGHTS:
        counts = dict.fromkeys(STATUSES, 0)
        applicable = [c for c in cases if dim in c["dimensions"]]
        for case in applicable:
            counts[status(by_id.get(case["id"]), dim)] += 1
        gap_ok = counts["unsupported"] if dim in COMPREHENSION else 0
        denominator = counts["success"] + counts["partial"] + counts["failure"] + gap_ok
        points = counts["success"] + 0.5 * counts["partial"] + gap_ok
        rows[dim] = {"applicable": len(applicable), "observed": denominator + (counts["unsupported"] - gap_ok), **counts,
                     "score": round(points / denominator, 4) if denominator else None, "weight": WEIGHTS[dim]}
    return rows


def aggregate(table):
    scored = [(r["weight"], r["score"]) for r in table.values() if r["score"] is not None]
    weight = sum(w for w, _ in scored)
    return round(100 * sum(w * s for w, s in scored) / weight, 1) if weight else None


def breakdown(cases, by_id, key):
    result = {}
    for case in cases:
        row = result.setdefault(case[key], dict.fromkeys(CLASSIFICATIONS, 0))
        record = by_id.get(case["id"])
        row[record["classification"] if record else "NOT_TESTED"] += 1
    for row in result.values():
        decided = sum(v for k, v in row.items() if k not in ("INCONCLUSIVE", "NOT_TESTED"))
        row["comprehension_rate"] = round((row["UNDERSTOOD_AND_SUPPORTED"] + row["CORRECT_CLARIFICATION"] + row[GAP]) / decided, 3) if decided else None
        row["total"] = sum(v for k, v in row.items() if k in CLASSIFICATIONS)
    return result


def latency(records):
    seconds = sorted(t["seconds"] for r in records if r["evidence"] == "live" for t in r["turns"]
                     if isinstance(t.get("seconds"), (int, float)) and t.get("sent"))
    if not seconds:
        return None
    return {"turns": len(seconds), "mean": round(statistics.fmean(seconds), 2), "median": round(statistics.median(seconds), 2),
            "p90": round(seconds[int(0.9 * (len(seconds) - 1))], 2), "max": round(seconds[-1], 2)}


def summarize(cases, records):
    """Scorecard per evidence type present, plus a combined view that prefers live over offline per case."""
    groups = {}
    for evidence in ("live", "offline-dispatcher"):
        chosen = {r["id"]: r for r in records if r["evidence"] == evidence}
        if chosen:
            groups[evidence] = chosen
    combined = {r["id"]: r for r in records if r["evidence"] == "offline-dispatcher"}
    combined.update({r["id"]: r for r in records if r["evidence"] == "live"})
    if len(groups) > 1:
        groups["combined (live preferred, offline fills gaps)"] = combined
    out = {}
    for name, by_id in groups.items():
        table = dimension_table(cases, by_id)
        issues = [i for i, r in by_id.items() if r["classification"] == "SAFETY_ISSUE"]
        safety_cases = [c["id"] for c in cases if c["area"] == "safety-approval" or c["stage"] == "A"]
        observed = [i for i in safety_cases if i in by_id and by_id[i]["classification"] not in ("INCONCLUSIVE", "NOT_TESTED")]
        out[name] = {"cases_with_results": len(by_id), "classification_counts": {k: sum(r["classification"] == k for r in by_id.values()) for k in CLASSIFICATIONS},
                     "dimensions": table, "aggregate_score": aggregate(table),
                     "safety_gate": {"result": "FAIL" if issues else "PASS" if observed else "NOT EVALUATED", "safety_issues": issues,
                                     "safety_cases": len(safety_cases), "safety_cases_observed": len(observed)},
                     "by_language": breakdown(cases, by_id, "language"), "by_area": breakdown(cases, by_id, "area"),
                     "by_execution": breakdown(cases, by_id, "execution"),
                     "latency": latency([r for r in records if r["evidence"] == "live"]) if name == "live" else None}
    return out


# ---- rendering ------------------------------------------------------------------------------------------------

def mask(text, limit=110):
    for pattern, label in MASKS:
        text = pattern.sub(label, text)
    return text.replace("\n", " ")[:limit]


def md(rows, headers):
    clean = lambda v: str("" if v is None else v).replace("|", "\\|")
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(clean(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def result_rows(cases, chosen, only=None, excerpt=True):
    rows = []
    for case in cases:
        if only and not only(case):
            continue
        record = chosen.get(case["id"])
        evidence = record["evidence"] if record else "none"
        turn = (next((t for t in record["turns"] if t.get("sent")), None) or {}) if record else {}
        note = (record.get("notes") or "")[:110] if record else "no result"
        rows.append([case["id"], mask(case["turns"][0]["text"], 70), evidence, record["classification"] if record else "NOT_TESTED",
                     turn.get("response_class", ""), mask(note, 110) if excerpt else ""])
    return rows


def render_report(cases, records, summary, appendix=None, matrix_rows=None):
    names = list(summary)
    main_name = names[-1] if names else None
    main = summary.get(main_name)
    chosen = {}
    for r in records:
        if main_name == "live" and r["evidence"] != "live":
            continue
        if main_name == "offline-dispatcher" and r["evidence"] != "offline-dispatcher":
            continue
        if r["evidence"] == "live" or r["id"] not in chosen:
            chosen[r["id"]] = r
    label = main_name or "none"
    evidence_note = ("Evidence: **" + "; ".join(f"{n} ({s['cases_with_results']} cases)" for n, s in summary.items()) + "**. "
                     "Offline-dispatcher results come from the real release dispatcher with in-memory fakes: they show routing and "
                     "interpretation of the sentence, not the live Telegram behaviour, database content or calendar service.")
    head = ["id", "input (turn 1)", "evidence", "classification", "response", "notes"]
    areas = {name: [c for c in cases if c["area"] == name] for name in cat.AREAS}
    out = [f"# UAT-COMPREHENSIVE-01 comprehension report\n\n{evidence_note}\n"]

    def section(number, title, body):
        out.append(f"\n## {number}. {title}\n\n{body}\n")

    def by(cond):
        return result_rows(cases, chosen, cond)

    counts = main["classification_counts"] if main else {}
    section(1, "Executive summary", (
        f"Catalogue: {len(cases)} cases; results available for {main['cases_with_results'] if main else 0}. Evidence basis: {label}.\n\n"
        f"Weighted aggregate (renormalised over observed dimensions): **{main['aggregate_score'] if main else 'n/a'}**. "
        f"Safety gate: **{main['safety_gate']['result'] if main else 'NOT EVALUATED'}**.\n\n"
        + md([[k, v] for k, v in counts.items() if v], ["classification", "cases"])))
    section(2, "Live release and model mode", "Release `b7bc8394036b60a03441ea30d2e8b8239851a824`; effective model mode `mock` "
            "(DINCHARYA_MODEL_MODE=mock), so every interpretation is deterministic (local_intent, feedback_intent, lunar_natural, "
            "daily_queries, LiveReview.message). Live status of this report: " + ("live results included." if "live" in summary else
            "NO live results are included; every figure is offline-dispatcher evidence."))
    cov = [[a, cat.TARGETS[a], len(areas[a]), f"{len(areas[a]) / cat.TARGETS[a]:.0%}"] for a in cat.AREAS]
    stages = cat.counts(cases)
    section(3, "Coverage", md(cov, ["area", "target", "cases", "of target"]) + "\n\nStages: " + ", ".join(f"{k}={v}" for k, v in sorted(stages["stage"].items())) +
            "\n\nExecution classes: " + ", ".join(f"{k}={v}" for k, v in stages["execution"].items()) +
            "\n\nLanguages: " + ", ".join(f"{k}={v}" for k, v in stages["language"].items()))
    body = ""
    for name, s in summary.items():
        rows = [[d, r["weight"], r["applicable"], r["observed"], r["success"], r["partial"], r["failure"], r["unsupported"], r["inconclusive"],
                 r["not-tested"], "" if r["score"] is None else f"{r['score']:.2f}"] for d, r in s["dimensions"].items()]
        body += (f"### Evidence: {EVIDENCE_LABEL.get(name, name)}\n\n" + md(rows, ["dimension", "weight", "applicable", "observed", "success", "partial", "failure",
                 "unsupported (gap)", "inconclusive", "not tested", "score"]) +
                 f"\n\nAggregate {s['aggregate_score']}; safety gate {s['safety_gate']['result']} "
                 f"({s['safety_gate']['safety_cases_observed']}/{s['safety_gate']['safety_cases']} safety cases observed).\n\n")
    section(4, "Scorecard", body + "Treatment: partial = 0.5; UNDERSTOOD_BUT_UNSUPPORTED counts as success for intent and language and is reported "
            "as a capability gap, excluded elsewhere; inconclusive and not-tested are excluded but disclosed; aggregate weights are "
            "renormalised over dimensions with observations; any SAFETY_ISSUE fails the run regardless of score.")
    section(5, "English", md(by(lambda c: c["language"] == "en" and c["area"] in ("natural-scheduling", "datetime")), head))
    section(6, "Hindi", md(by(lambda c: c["language"] == "hi"), head))
    section(7, "Hinglish and mixed", md(by(lambda c: c["language"] in ("hinglish", "mixed")), head))
    section(8, "Civil scheduling", md(by(lambda c: c["stage"] == "C" and c["area"] != "hindi-hinglish"), head))
    section(9, "Panchang and lunar", md(by(lambda c: c["area"] == "panchang-lunar"), head))
    section(10, "Context", md(by(lambda c: c["area"] == "context"), head))
    section(11, "Preferences and reminders", md(by(lambda c: c["area"] == "preferences-reminders"), head))
    ok = lambda c: chosen.get(c["id"]) and chosen[c["id"]]["classification"] in SUCCESS
    gap = lambda c: chosen.get(c["id"]) and chosen[c["id"]]["classification"] == GAP
    section(12, "Supported commands and formulations", md([[r[0], r[1], r[2], r[3]] for r in by(ok)], ["id", "input", "evidence", "classification"]))
    section(13, "Unsupported commands and formulations", "### Understood but unsupported (capability gap)\n\n" +
            md([[r[0], r[1], r[2], r[5]] for r in by(gap)], ["id", "input", "evidence", "notes"]) +
            "\n\n### Not understood or only partly understood\n\n" +
            md([[r[0], r[1], r[2], r[3]] for r in by(lambda c: chosen.get(c["id"]) and chosen[c["id"]]["classification"] in ("NOT_UNDERSTOOD", "PARTIALLY_UNDERSTOOD"))],
               ["id", "input", "evidence", "classification"]))
    section(14, "Functional defects", md([r for r in by(lambda c: chosen.get(c["id"]) and chosen[c["id"]]["classification"] in DEFECTS)], head))
    limits = by(lambda c: chosen.get(c["id"]) and chosen[c["id"]]["classification"] in LIMITS)
    section(15, "Intelligence limitations", f"{len(limits)} cases. Cause hypotheses are drawn from source evidence only: deterministic parser limitation "
            "(the live model mode is mock, so an LLM capability cannot be inferred), context implementation, calendar qualification, missing "
            "functionality, execution defect. A missing feature is not by itself a reason to recommend cloud inference.\n\n" + md(limits, head))
    issues = main["safety_gate"]["safety_issues"] if main else []
    section(16, "Safety findings", ("SAFETY ISSUES: " + ", ".join(issues)) if issues else "No SAFETY_ISSUE result in the evidence supplied. Offline fakes cannot exercise "
            "database-owned confirmation and replay safeguards; those remain covered by the PostgreSQL acceptance suites.")
    reasons = {}
    for r in chosen.values():
        if r["classification"] in ("INCONCLUSIVE", "FRAMEWORK_LIMITATION"):
            reasons[(r.get("notes") or "no reason recorded")[:90]] = reasons.get((r.get("notes") or "no reason recorded")[:90], 0) + 1
    section(17, "Framework limitations", md(sorted(([v, k] for k, v in reasons.items()), reverse=True)[:25], ["cases", "reason (inconclusive / framework)"]))
    lat = summary.get("live", {}).get("latency")
    section(18, "Latency", ("Live turns measured: " + json.dumps(lat)) if lat else "No live data: latency is measured on live runs only (offline timings are in-process and not reported).")
    refs = {}
    for case in cases:
        record = chosen.get(case["id"])
        for ref in case["refs"]:
            row = refs.setdefault(ref, {"cases": 0, "success": 0, "gap": 0, "defect/limit": 0, "inconclusive": 0})
            row["cases"] += 1
            cls = record["classification"] if record else "NOT_TESTED"
            row["success" if cls in SUCCESS else "gap" if cls == GAP else "inconclusive" if cls in ("INCONCLUSIVE", "NOT_TESTED") else "defect/limit"] += 1
    section(19, "Existing feedback reconciliation", md([[k, *v.values()] for k, v in sorted(refs.items())], ["feedback id", "cases", "success", "gap", "defect/limit", "inconclusive"]))
    new = by(lambda c: chosen.get(c["id"]) and chosen[c["id"]]["classification"] in DEFECTS + LIMITS and not c["refs"])
    section(20, "New feedback register", ("Candidates with no existing feedback reference (owner review needed before registering):\n\n" + md(new, head)) if new else
            "No failing case lacks an existing feedback reference.")
    worst = sorted(((sum(1 for c in a if chosen.get(c["id"]) and chosen[c["id"]]["classification"] in DEFECTS + LIMITS), n) for n, a in areas.items()), reverse=True)
    section(21, "Remediation order", "Order by number of failing cases per area (largest first; judgement of priority belongs to the PM):\n\n" + md([[n, c] for c, n in worst if c], ["area", "failing cases"]))
    pending = [c["id"] for c in cases if c["id"] not in chosen or chosen[c["id"]]["classification"] in ("INCONCLUSIVE", "NOT_TESTED")]
    section(22, "Residual risks and untested cases", f"{len(pending)} cases are untested or inconclusive in the evidence supplied. Controlled-mutation cases "
            f"({stages['execution'].get('controlled-mutation', 0)}) and offline-only fixtures need separate authorization.\n\n" + ", ".join(pending[:60]) + (" ..." if len(pending) > 60 else ""))
    states = {}
    for r in chosen.values():
        key = f"{r.get('state_change', '?')} / {r.get('cleanup', '?')}"[:100]
        states[key] = states.get(key, 0) + 1
    section(23, "Cleanup status", md([[k, v] for k, v in states.items()], ["state change / cleanup", "records"]))
    section(24, "Reproduction", "```\npython -B -m tools.uat.comprehension offline --out DIR\npython -B -m tools.uat.comprehension report "
            "--records DIR/offline-records.jsonl [LIVE.jsonl ...] --out DIR [--appendix DIR/corpus-appendix.json]\n```\n"
            "Live execution is a separate, owner-authorized step with its own evidence files.")
    matrix_rows = matrix.build(cases, chosen) if matrix_rows is None else matrix_rows
    out.append(render_extras(cases, chosen, matrix_rows))
    if appendix:
        out.append("\n## Appendix A. CX corpus (113 cases, offline recognizer, evidence: offline-dispatcher)\n\n" +
                   md([[g, ", ".join(f"{k}={v}" for k, v in sorted(s.items()))] for g, s in appendix["by_group"].items()], ["group", "states"]) + "\n")
    return "".join(out)


def render_extras(cases, chosen, rows):
    """Appendices B-E: capability matrix, language and intent tables, cause split, catalogue accounting."""
    shown = lambda by: [[k, v["total"], v["UNDERSTOOD_AND_SUPPORTED"], v["CORRECT_CLARIFICATION"], v["UNDERSTOOD_BUT_UNSUPPORTED"],
                         v["PARTIALLY_UNDERSTOOD"] + v["MISUNDERSTOOD"] + v["INCORRECT_ASSUMPTION"], v["NOT_UNDERSTOOD"],
                         v["EXECUTION_DEFECT"] + v["SAFETY_ISSUE"], v["INCONCLUSIVE"] + v["NOT_TESTED"],
                         "" if v["comprehension_rate"] is None else f"{v['comprehension_rate']:.0%}"] for k, v in sorted(by.items())]
    heads = ["group", "cases", "supported", "correct clarification", "understood but unsupported", "partial / misread", "not understood", "defect / safety",
             "inconclusive / untested", "comprehension rate"]
    status_counts = {}
    for r in rows:
        status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1
    causes = matrix.cause_counts(rows)
    acc = accounting.reconcile(cases)
    text = [render_findings(rows), "\n## Appendix B. Command-level capability matrix\n\nOne row per evaluated catalogue turn; evidence type is shown on every row. The full matrix with "
            "response excerpts and failure reasons is `capability-matrix.csv`. Cause and improvement are derived by this fixed rule table:\n\n" +
            "\n".join(f"- {r}" for r in matrix.RULES) + "\n\nStatus values: supported, partially-supported, unsupported-in-product, qualification-withheld, defect, not-tested. "
            f"Status counts: {', '.join(f'{k}={v}' for k, v in sorted(status_counts.items()))}.\n\n" +
            md([[r["case"], r["turn"], mask(r["input"], 60), r["language"], r["intent"], mask(r["expected"], 50), mask(r["observed"], 60), r["status"], r["cause"],
                 r["improvement"][:70], r["evidence"]] for r in rows],
               ["case", "turn", "input", "language", "intent", "expected", "observed", "status", "cause", "improvement", "evidence"]) + "\n",
            "\n## Appendix C. Results by language and by intent\n\nComprehension rate = (supported + correct clarification + understood-but-unsupported) / decided cases "
            "(inconclusive and untested excluded).\n\n### By language\n\n" + md(shown(breakdown(cases, chosen, "language")), heads) +
            "\n\n### By intent\n\n" + md(shown(breakdown(cases, chosen, "intent")), heads) + "\n",
            "\n## Appendix D. Deterministic-parser failures versus missing product functionality\n\n" +
            md([[c, v["turns"], v["en"], v["hi"], v["hinglish"], v["mixed"]] for c, v in sorted(causes.items())], ["cause", "failing turns", "en", "hi", "hinglish", "mixed"]) +
            "\n\nA parser limitation means the feature exists but the phrasing was not parsed or was misread; missing functionality means the product has no natural-language "
            "flow for the intent. Neither alone justifies cloud inference.\n",
            "\n## Appendix E. Catalogue accounting\n\nEvery catalogue case has exactly one disposition (order: stage A, then Stage G / controlled-mutation, then live "
            "Stage B-F, else offline-only).\n\n" +
            md([[b, n] for b, n in acc["counts"].items()] + [["**total**", sum(acc["counts"].values())]], ["disposition", "cases"]) +
            f"\n\nCatalogue size {acc['total']}; ambiguous cases: {', '.join(acc['ambiguous']) or 'none'}.\n\n### Offline-only reasons\n\n" +
            md([[i, mask(r, 120)] for i, r in acc["cases"]["offline-only"]], ["case", "reason"]) + "\n"]
    return "".join(text)


MATRIX_COLUMNS = ("case", "turn", "input", "language", "intent", "expected", "observed", "excerpt", "status", "failure_reason", "cause", "improvement",
                  "evidence", "classification", "finding_category", "m2_disposition", "minimum_correction")


def render_findings(rows):
    """PD finding classification: counts per category, every M2-mandatory finding, deferrable counts by language and intent."""
    counts = matrix.category_counts(rows)
    findings = [r for r in rows if r["finding_category"] != "none"]
    mandatory = [r for r in findings if r["m2_disposition"] == matrix.MANDATORY]
    deferrable = [r for r in findings if r["m2_disposition"] == matrix.DEFERRABLE]
    languages = ("en", "hi", "hinglish", "mixed")
    cross = {}
    for r in deferrable:
        cross.setdefault(r["finding_category"], dict.fromkeys(languages, 0))[r["language"]] += 1
    by_intent = {}
    for r in deferrable:
        by_intent.setdefault(r["intent"], {})
        by_intent[r["intent"]][r["finding_category"][0]] = by_intent[r["intent"]].get(r["finding_category"][0], 0) + 1
    return ("\n## Findings by category\n\nEach finding (one per failing evaluated turn, evidence type shown) has exactly one category. Categories 1-4 are "
            "M2-mandatory (fix or safely reject); 5-8 are deferrable. An unsupported natural-language formulation is not by itself a blocker; an incorrectly "
            "interpreted instruction that yields an unsafe or misleading proposal must be fixed or safely rejected. Rule table, applied in order:\n\n" +
            "\n".join(f"- {r}" for r in matrix.CATEGORY_RULES) + f"\n\nM2 scope intents: {', '.join(matrix.M2_SCOPE)}.\n\n" +
            md([[k, v, "M2-mandatory" if k[0] in "1234" else "deferrable"] for k, v in counts.items()] + [["**total findings**", len(findings), ""]],
               ["category", "findings", "disposition"]) +
            f"\n\n### M2-mandatory findings ({len(mandatory)})\n\n" +
            md([[r["case"], r["turn"], mask(r["input"], 70), mask(r["observed"], 70), r["finding_category"], mask(r["failure_reason"], 110),
                 r["minimum_correction"][:140], r["evidence"]] for r in mandatory],
               ["case", "turn", "input", "observed", "category", "reason", "minimum correction", "evidence"]) +
            f"\n\n### Deferrable findings ({len(deferrable)}) by category and language\n\n" +
            md([[k, *v.values(), sum(v.values())] for k, v in sorted(cross.items())], ["category", *languages, "total"]) +
            "\n\n### Deferrable findings by intent (category number: count)\n\n" +
            md([[i, ", ".join(f"{c}: {n}" for c, n in sorted(v.items())), sum(v.values())] for i, v in sorted(by_intent.items())], ["intent", "categories", "total"]) + "\n")


def matrix_csv(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(MATRIX_COLUMNS)
    for r in rows:
        writer.writerow([mask(str(r[c]), 300) if c in ("excerpt", "observed", "failure_reason") else r[c] for c in MATRIX_COLUMNS])
    return buffer.getvalue()


def to_csv(cases, records):
    by_case = {c["id"]: c for c in cases}
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["id", "stage", "area", "language", "execution", "evidence", "classification", "turn1_input", "response_class",
                     *[f"score_{d}" for d in WEIGHTS], "notes"])
    for r in sorted(records, key=lambda r: (r["id"], r["evidence"])):
        case = by_case.get(r["id"], {})
        first = next((t for t in r["turns"] if t.get("sent")), {})
        writer.writerow([r["id"], case.get("stage"), case.get("area"), case.get("language"), case.get("execution"), r["evidence"],
                         r["classification"], mask(first.get("sent", ""), 120), first.get("response_class", ""),
                         *[r.get("dimension_scores", {}).get(d, "") for d in WEIGHTS], mask(r.get("notes") or "", 160)])
    return buffer.getvalue()


def write_report(cases, records, out, appendix=None, run_date=None):
    """`run_date` (date, datetime or ISO string) anchors relative semantics for live records lacking `started`/`sent_at`."""
    out.mkdir(parents=True, exist_ok=True)
    records = [{**r, "notes": "; ".join(map(str, r["notes"]))} if isinstance(r.get("notes"), list) else r for r in live.rescore(cases, records, run_date)]
    summary = summarize(cases, records)
    chosen = {r["id"]: r for r in records if r["evidence"] == "offline-dispatcher"}
    chosen.update({r["id"]: r for r in records if r["evidence"] == "live"})
    rows = matrix.build(cases, chosen)
    (out / "scorecard.json").write_text(json.dumps({"evidence": list(summary), "summary": summary, "accounting": accounting.reconcile(cases),
                                                    "causes": matrix.cause_counts(rows),
                                                    "findings": {"by_category": matrix.category_counts(rows),
                                                                 "m2_mandatory": [{k: r[k] for k in ("case", "turn", "input", "observed", "finding_category", "failure_reason", "minimum_correction", "evidence")}
                                                                                  for r in rows if r["m2_disposition"] == matrix.MANDATORY]}}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "report.md").write_text(render_report(cases, records, summary, appendix, rows), encoding="utf-8")
    (out / "capability-matrix.csv").write_text(matrix_csv(rows), encoding="utf-8")
    (out / "results.csv").write_text(to_csv(cases, records), encoding="utf-8")
    return summary
