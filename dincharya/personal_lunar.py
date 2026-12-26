"""Personal lunar projection candidates gated by pinned Delhi civil-day evidence."""
from datetime import date
import json

from prototypes.panchang.astronomy import Unsupported
from prototypes.panchang.guarded import REFERENCE_PATH
from prototypes.panchang.recurrence import LunarRule, logical_key


def rule_key(rule):
    return f"{rule.month}-{rule.convention}-{rule.paksha}-{rule.tithi}"


WITHHELD = {
    "skipped_at_sunrise": "skipped",
    "repeated_requires_policy": "repeated",
    "no_occurrence_in_window": "no_occurrence",
    "multiple_occurrences_require_narrower_window": "ambiguous",
    "sunrise_models_disagree": "ambiguous",
    "delhi_reference_disagreement": "ambiguous",
    "boundary_uncertainty": "ambiguous",
}


def compare_window(calendar, rule, start, end):
    """Diagnostics only. An astronomical choice alone carries no write authority."""
    try:
        return {"status": "calculated", "selection": calendar(rule, start, end)}
    except Unsupported as exc:
        return {"status": WITHHELD.get(str(exc), "unqualified")}


def assessment(calendar, rule, year, *, diagnose_unregistered=False):
    rule = LunarRule(**rule)
    if rule.intercalation not in ("ordinary", "adhika") or rule.month is None or not 1901 <= year <= 2099:
        return {"status": "unqualified"}
    historical = json.loads(REFERENCE_PATH.with_name("historical-references.json").read_bytes())
    recent = json.loads(REFERENCE_PATH.with_name("personal-annual-references.json").read_bytes())
    rows = historical["future_comparisons"] + recent["rows"]
    matches = [r for r in rows if r["year"] == year and r["rule"] == rule_key(rule)
               and r.get("intercalation", "ordinary") == rule.intercalation]
    if len(matches) > 1:
        return {"status": "ambiguous"}
    registered = bool(matches and matches[0]["selected"])
    if not matches and not diagnose_unregistered:
        return {"status": "unqualified"}
    result = compare_window(calendar, rule, date(year, 1, 1), date(year + 1, 1, 1))
    if result["status"] != "calculated":
        return result
    if not registered:
        # Never return a proposed date without independent, agreed evidence.
        return {"status": "unqualified"}
    verified = result["selection"]
    selection = matches[0].get("selection", "single")
    dawns = verified["sunrise_dates"]
    if verified["selected_date"] != matches[0]["selected"]:
        return {"status": "ambiguous"}
    if selection == "single":
        if len(dawns) != 1:
            return {"status": "ambiguous"}
    elif len(dawns) != 2 or selection not in ("first", "last") or rule.repeated != selection:
        return {"status": "repeated"}
    return {"status": "qualified", "candidate": dict(
        day=verified["selected_date"], year=year, rule=rule_key(rule),
        month_kind=rule.intercalation, identity=logical_key(verified["identity"]))}


def candidate(calendar, rule, year):
    """Compatibility interface. Only independently qualified dates are emitted."""
    return assessment(calendar, rule, year).get("candidate")
