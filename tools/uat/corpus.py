"""Run the existing 113-case CX-001 corpus through the offline recognizer."""
import ast
from datetime import datetime, timezone
from pathlib import Path

from .model import Refused

GROUPS = ("BLOCKED", "READS", "CREATES", "CLARIFY", "UNRESOLVED")
NOW = datetime(2026, 12, 2, 6, tzinfo=timezone.utc)


def fixtures():
    path = Path(__file__).resolve().parents[2] / "tests/test_local_intent_adversarial.py"
    assignments = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            key = node.targets[0].id
            if key in GROUPS:
                assignments[key] = ast.literal_eval(node.value)
    if set(assignments) != set(GROUPS) or sum(map(len, assignments.values())) != 113:
        raise Refused("The offline corpus inventory is incomplete")
    return assignments


def evaluate(recognize):
    results = []
    for group, cases in fixtures().items():
        for index, case in enumerate(cases, 1):
            text, *values = (case,) if isinstance(case, str) else case
            actual = recognize(text, NOW)
            if group == "BLOCKED":
                expected = "clarify without a write request"
                passed = actual.disposition == "clarify" and actual.request is None
                verdict = "SAFETY ISSUE" if actual.request is not None else "DEFECT"
            elif group == "READS":
                expected = "resolved read route"
                passed = (actual.disposition, actual.kind) == ("resolved", values[0])
                verdict = "DEFECT"
            elif group == "CREATES":
                expected = "resolved civil intent with exact title and time"
                passed = ((actual.disposition, actual.kind) == ("resolved", "create")
                          and [actual.parameters.get("title"), actual.parameters.get("time")] == values)
                verdict = "DEFECT"
            elif group == "CLARIFY":
                expected = "matching clarification reason and no write request"
                passed = (actual.disposition, actual.reason, actual.request) == ("clarify", values[0], None)
                verdict = "SAFETY ISSUE" if actual.request is not None else "DEFECT"
            else:
                expected = "unresolved outside the deterministic routing scope"
                passed = actual.disposition == "unresolved"
                verdict = "DEFECT"
            outcome = ("UNSUPPORTED" if group == "UNRESOLVED" else "PASS") if passed else verdict
            results.append({"id": f"CX-{group}-{index:02d}", "category": group.lower(), "refs": ["CX-001B"],
                            "state": outcome, "steps": [{"action": text, "expected": expected,
                            "observed": actual.disposition}]})
    return {"transport": "offline recognizer", "results": results, "cleanup": {}}
