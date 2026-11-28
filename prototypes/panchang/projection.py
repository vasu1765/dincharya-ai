"""Parameterized Delhi lunar candidate projection, independent of schedule writes."""
from dataclasses import dataclass
from datetime import date, datetime

from .astronomy import DELHI, Unsupported, aware
from .guarded import MODELS, delhi_observations, edge_window, guard_selection, publisher_endpoints
from .recurrence import DATE_GUARD_SECONDS, LunarRule, RecurrenceResearch, logical_key


@dataclass(frozen=True)
class Candidate:
    calendar_key: str | None
    date: date | None
    anchor: date
    reason: str
    minimum_margin_seconds: float | None = None


@dataclass(frozen=True)
class Projection:
    rule: LunarRule
    first: date
    end: date
    candidates: tuple[Candidate, ...]
    model_profiles: tuple[str, str]


def _indexed(rows):
    result={}
    for row in rows:
        if row["identity"] is None:
            raise Unsupported("unstable_calendar_identity")
        key=logical_key(row["identity"])
        if key in result:
            raise Unsupported("duplicate_calendar_identity")
        result[key]=row
    return result


class LunarProjector:
    """Use two approved research hypotheses and preserve all review outcomes.

    A forecast is calculation evidence. A scheduler still needs a separately
    authorized profile and an approved series before committing it.
    """

    def __init__(self, astronomy, *, civil_references=(), transition_references=()):
        self.astronomy=astronomy
        self.models=tuple(RecurrenceResearch(astronomy,model) for model in MODELS)
        self.civil_references=delhi_observations()+tuple(civil_references)
        self.transition_references=publisher_endpoints()+tuple(transition_references)

    def from_birth(self, instant, *, basis, convention="purnimanta", repeated="review"):
        """Birthdays and wedding anniversaries share the same guarded basis."""
        instant=aware(instant)
        rules=[model.from_birth(instant,basis=basis,convention=convention,repeated=repeated)
               for model in self.models]
        if rules[0]!=rules[1]:
            raise Unsupported("birth_interpretation_disagreement")
        day=instant.astimezone(DELHI).date()
        times=([instant] if basis=="instant" else
               [self.astronomy.sunrise(day,model) for model in MODELS])
        if basis=="sunrise" and any(w==day.isoformat() and n!=rules[0].ordinal
                                    for w,n in self.civil_references):
            raise Unsupported("delhi_reference_disagreement")
        for when in times:
            interval=self.astronomy.tithi_interval(when)
            for name,n in (("start",rules[0].ordinal),("end",rules[0].ordinal%30+1)):
                edge=datetime.fromisoformat(interval[name])
                lo,hi=edge_window(edge,n,self.transition_references)
                if ((when-hi).total_seconds()<=DATE_GUARD_SECONDS
                        and (when-lo).total_seconds()>=-DATE_GUARD_SECONDS):
                    raise Unsupported("birth_boundary_uncertainty")
        return rules[0]

    def annual(self, rule, year):
        if not isinstance(rule,LunarRule) or rule.month is None or type(year) is not int or not 1901<=year<=2099:
            raise Unsupported("annual_projection_requires_named_month_and_supported_year")
        # Civil-year search can include distinct lunar years. Identity is always
        # lunation-based, so each genuinely different lunar occurrence stays distinct.
        return self.project(rule,date(year,1,1),date(year+1,1,1))

    def monthly(self, rule, first, end):
        if not isinstance(rule,LunarRule) or rule.month is not None:
            raise Unsupported("monthly_projection_requires_unfixed_month")
        return self.project(rule,first,end)

    def project(self, rule, first, end):
        if (not isinstance(rule,LunarRule) or type(first) is not date or type(end) is not date
                or not date(1901,1,1)<=first<end<=date(2100,1,1) or (end-first).days>366):
            raise Unsupported("projection_window_outside_calculation_range")
        results=[model.preview(rule,first,end) for model in self.models]
        profiles=tuple(result["profile"] for result in results)
        left,right=(_indexed(result["occurrences"]) for result in results)
        if left.keys()!=right.keys():
            raise Unsupported("sunrise_models_disagree_on_window_membership")
        occurrences=[]
        for key,row in left.items():
            try:
                selected=guard_selection(self.astronomy,rule,row,right[key],model_profiles=profiles,
                                         references=self.civil_references,endpoints=self.transition_references)
            except Unsupported as exc:
                # Anchor the review across windows even when the interval spans
                # midnight or a repeated sunrise straddles a projection boundary.
                anchor=min(row["sunrise_dates"]+right[key]["sunrise_dates"],default=None)
                when=date.fromisoformat(anchor) if anchor else datetime.fromisoformat(row["start"]).astimezone(DELHI).date()
                if first<=when<end:
                    occurrences.append(Candidate(key,None,when,str(exc)))
                elif exc.args[0]=="sunrise_models_disagree":
                    raise Unsupported("sunrise_models_disagree_on_review_anchor") from None
                continue
            when=date.fromisoformat(selected["selected_date"])
            if not first<=when<end:
                raise Unsupported("projected_date_outside_window")
            occurrences.append(Candidate(key,when,when,selected["reason"],selected["minimum_margin_seconds"]))
        return Projection(rule,first,end,tuple(occurrences),profiles)
