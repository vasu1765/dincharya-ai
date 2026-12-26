"""Bounded fasting-date predicates. Exceptional observances remain separately reviewed."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .astronomy import Unsupported
from .guarded import MODELS, edge_window, publisher_endpoints
from .recurrence import DATE_GUARD_SECONDS


@dataclass(frozen=True, slots=True)
class Dawn:
    day: date
    sunrise_tithi: int | None
    arunodaya_tithi: int | None


@dataclass(frozen=True, slots=True)
class FastDate:
    day: date | None
    reason: str
    # The bounded predicate does not certify exceptional Mahadvadashi or Parana.
    scope: str = "ordinary-date-predicate"


def evaluate(dawns, ordinal, tradition):
    """Compare clear single-sunrise cases under explicit Smarta or Gaudiya policy."""
    if (ordinal not in (11,26) or tradition not in ("smarta","iskcon") or len(dawns)!=5
            or any(not isinstance(row,Dawn) or type(row.day) is not date for row in dawns)
            or any(b.day!=a.day+timedelta(days=1) for a,b in zip(dawns,dawns[1:]))):
        raise Unsupported("observance_requires_exact_tradition_and_five_consecutive_days")
    required = ("sunrise_tithi",) if tradition=="smarta" else ("sunrise_tithi","arunodaya_tithi")
    if any(type(getattr(row,name)) is not int or not 1<=getattr(row,name)<=30 for row in dawns for name in required):
        return FastDate(None,"sunrise_or_arunodaya_boundary_withheld")
    matches=[i for i,row in enumerate(dawns) if row.sunrise_tithi==ordinal]
    if not matches:
        return FastDate(None,"skipped_or_outside_window")
    if len(matches)!=1:
        return FastDate(None,"repeated_ekadashi_requires_tradition_review")
    index=matches[0]
    if not 1<=index<=2 or dawns[index-1].sunrise_tithi!=ordinal-1:
        return FastDate(None,"incomplete_clear_case_neighbors")
    selected=dawns[index]
    if tradition=="smarta":
        return FastDate(selected.day,"smarta_clear_sunrise")
    if (dawns[index+1].sunrise_tithi,dawns[index+2].sunrise_tithi)!=(ordinal+1,ordinal+2):
        return FastDate(None,"dvadasi_exception_requires_review")
    if selected.arunodaya_tithi==ordinal:
        return FastDate(selected.day,"gaudiya_arunodaya_clear")
    if selected.arunodaya_tithi==ordinal-1 and dawns[index+1].arunodaya_tithi==ordinal+1:
        return FastDate(dawns[index+1].day,"gaudiya_dashami_contamination_move_to_clear_dvadasi")
    return FastDate(None,"gaudiya_dawn_placement_requires_review")


def forecast(astronomy, first, ordinal, tradition, *, endpoints=None):
    """Calculate the predicate on both Delhi dawn hypotheses, without future publisher data."""
    if type(first) is not date:
        raise Unsupported("a Delhi civil start date is required")
    endpoints=publisher_endpoints() if endpoints is None else tuple(endpoints)
    guard=timedelta(seconds=DATE_GUARD_SECONDS)
    def ordinal_at(when):
        item=astronomy.tithi_interval(when)
        start=edge_window(datetime.fromisoformat(item["start"]),item["ordinal"],endpoints)
        end=edge_window(datetime.fromisoformat(item["end"]),item["ordinal"]%30+1,endpoints)
        if not start[1]+guard<when<end[0]-guard:
            return None
        return item["ordinal"]
    results=[]
    for model in MODELS:
        days=[]
        for step in range(5):
            day=first+timedelta(days=step)
            sunrise=astronomy.sunrise(day,model)
            arunodaya=ordinal_at(sunrise-timedelta(minutes=96)) if tradition=="iskcon" else None
            days.append(Dawn(day,ordinal_at(sunrise),arunodaya))
        results.append(evaluate(days,ordinal,tradition))
    return results[0] if results[0]==results[1] else FastDate(None,"delhi_sunrise_hypotheses_disagree")
