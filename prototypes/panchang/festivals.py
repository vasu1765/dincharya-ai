"""Conservative festival research rules, separate from personal recurrence."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from skyfield import almanac

from .astronomy import DELHI, MODELS, Unsupported, aware
from .guarded import MODELS as GUARDED_MODELS
from .investigation import LahiriHypothesis
from .recurrence import DATE_GUARD_SECONDS, RecurrenceResearch


@dataclass(frozen=True)
class DayWindows:
    day: date
    sunrise: datetime
    sunset: datetime
    next_sunrise: datetime

    def __post_init__(self):
        first,last,next_first=map(aware,(self.sunrise,self.sunset,self.next_sunrise))
        if (not first<last<next_first or first.astimezone(DELHI).date()!=self.day
                or last.astimezone(DELHI).date()!=self.day
                or next_first.astimezone(DELHI).date()!=self.day+timedelta(days=1)):
            raise Unsupported("invalid_observance_day_geometry")

    def window(self, name):
        daylight=self.sunset-self.sunrise
        night=self.next_sunrise-self.sunset
        if name=="sunrise":
            return self.sunrise,self.sunrise
        if name=="arunodaya_and_sunrise":
            return self.sunrise-timedelta(minutes=96),self.sunrise
        if name=="madhyahna":
            return self.sunrise+2*daylight/5,self.sunrise+3*daylight/5
        if name=="madhyahna_midpoint":
            middle=self.sunrise+daylight/2
            return middle,middle
        if name=="aparahna":
            return self.sunrise+3*daylight/5,self.sunrise+4*daylight/5
        if name=="nishita":
            middle=self.sunset+night/2
            return middle-night/30,middle+night/30
        if name=="pradosha":
            return self.sunset,self.sunset+night/5
        if name=="daylight":
            return self.sunrise,self.sunset
        raise Unsupported("unreviewed_observance_window")


@dataclass(frozen=True)
class LunarInterval:
    start: datetime
    end: datetime
    ordinal: int
    purnimanta: str
    intercalation: str


@dataclass(frozen=True)
class FestivalRule:
    name: str
    tradition: str
    ordinals: tuple[int, ...]
    purnimanta: str | None
    window: str
    required_evidence: tuple[str, ...] = ()
    day_offset: int = 0
    allow_clear_overlap: bool = False


# The explicit first-pass profiles support clear cases only. A required fact
# must come from independently reviewed evidence for that exact local date.
RULES={
    ("ekadashi","smarta"): FestivalRule("Ekadashi","Smarta",(11,26),None,"sunrise"),
    ("ekadashi","iskcon"): FestivalRule("Ekadashi","ISKCON",(11,26),None,"arunodaya_and_sunrise",
                                      ("mahadvadashi_excluded",)),
    ("ram_navami","delhi"): FestivalRule("Ram Navami","Delhi",(9,),"chaitra","madhyahna_midpoint"),
    ("janmashtami","smarta"): FestivalRule("Janmashtami","Smarta",(23,),"bhadrapada","nishita",
                                         ("rohini_policy_reviewed",)),
    ("janmashtami","iskcon"): FestivalRule("Janmashtami","ISKCON",(23,),"bhadrapada","arunodaya_and_sunrise",
                                         ("gaudiya_policy_reviewed",)),
    ("maha_shivaratri","delhi"): FestivalRule("Maha Shivaratri","Delhi",(29,),"phalguna","nishita"),
    ("holika_dahan","delhi"): FestivalRule("Holika Dahan","Delhi",(15,),"phalguna","pradosha",("bhadra_clear",)),
    ("holi","delhi"): FestivalRule("Holi","Delhi",(15,),"phalguna","pradosha",("bhadra_clear",),1),
    ("diwali","delhi"): FestivalRule("Diwali Lakshmi Puja","Delhi",(30,),"kartika","pradosha",
                                    ("lakshmi_puja_policy_reviewed",)),
    ("chaitra_navaratri","delhi"): FestivalRule("Chaitra Navaratri","Delhi",(1,),"chaitra","sunrise",
                                             ("ghatasthapana_window_reviewed",)),
    ("sharad_navaratri","delhi"): FestivalRule("Sharad Navaratri","Delhi",(1,),"ashvina","sunrise",
                                             ("ghatasthapana_window_reviewed",)),
    ("vijayadashami","delhi"): FestivalRule("Vijayadashami","Delhi",(10,),"ashvina","aparahna",
                                         ("tie_policy_reviewed",)),
    ("raksha_bandhan","delhi"): FestivalRule("Raksha Bandhan","Delhi",(15,),"shravana","aparahna",
                                           ("bhadra_clear",)),
    ("ganesh_chaturthi","delhi"): FestivalRule("Ganesh Chaturthi","Delhi",(4,),"bhadrapada","madhyahna",allow_clear_overlap=True),
}


@dataclass(frozen=True)
class Observance:
    day: date | None
    reason: str


def evaluate(rule, geometry, intervals, *, evidence=None):
    """Apply one profile to an explicit complete consecutive-day search.

    Partial overlap, tied civil dates and missing ritual facts require review.
    The implementation does not move a skipped or contaminated observance
    to the following day by guessing a regional exception.
    """
    if not isinstance(rule,FestivalRule) or not 2<=len(geometry)<=5:
        raise Unsupported("observance_search_requires_bounded_day_window")
    if any(b.day!=a.day+timedelta(days=1) for a,b in zip(geometry,geometry[1:])):
        raise Unsupported("observance_search_window_has_gap")
    intervals=tuple(intervals)
    if any(not aware(i.start)<aware(i.end) for i in intervals):
        raise Unsupported("invalid_observance_interval")
    evidence=evidence or {}
    matches=[]
    uncertain=False
    margin=timedelta(seconds=DATE_GUARD_SECONDS)
    for item in geometry:
        lower,upper=item.window(rule.window)
        for interval in intervals:
            if (interval.ordinal not in rule.ordinals or interval.intercalation!="ordinary"
                    or rule.purnimanta is not None and rule.purnimanta!=interval.purnimanta):
                continue
            if interval.start-margin>upper or interval.end+margin<lower:
                continue
            if rule.allow_clear_overlap:
                overlap=min(upper,interval.end-margin)-max(lower,interval.start+margin)
                clear=overlap>margin
            else:
                clear=interval.start+margin<lower and interval.end-margin>upper
            if not clear or not all(field in evidence.get(item.day,()) for field in rule.required_evidence):
                uncertain=True
                continue
            matches.append(item.day+timedelta(days=rule.day_offset))
    if uncertain:
        return Observance(None,"overlap_or_ritual_policy_requires_review")
    if len(matches)!=1:
        return Observance(None,"ambiguous_observance" if matches else "no_qualified_observance")
    return Observance(matches[0],"clear_research_window")


def daylight_ingress(geometry, sign, instant):
    """Makara ingress is a solar event. Night-time ritual rules need review."""
    instant=aware(instant)
    if sign!="makara" or instant.astimezone(DELHI).date()!=geometry.day:
        return Observance(None,"unqualified_solar_ingress")
    guard=timedelta(seconds=DATE_GUARD_SECONDS)
    if not geometry.sunrise+guard<instant<geometry.sunset-guard:
        return Observance(None,"night_or_boundary_ingress_requires_review")
    return Observance(geometry.day,"clear_research_window")


def compare_traditions(smarta, vaishnava):
    """One neutral result, grouping same-day traditions and retaining review."""
    by_day={}
    withheld=[]
    for label,result in (("Smarta",smarta),("ISKCON Vaishnava",vaishnava)):
        if not isinstance(result,Observance):
            raise Unsupported("verified_tradition_results_required")
        if result.day is None:
            withheld.append(label)
        else:
            by_day.setdefault(result.day,[]).append(label)
    return tuple((day,tuple(labels)) for day,labels in sorted(by_day.items())),tuple(withheld)


class FestivalCalendar:
    """Bounded offline gateway from the pinned sky to explicit ritual policies."""

    def __init__(self, astronomy):
        self.sky=astronomy
        self.labels=RecurrenceResearch(astronomy)

    def _geometry(self,day,model):
        midnight=datetime.combine(day,time(),DELHI)
        sunset,found=almanac.find_settings(self.sky.observer,self.sky.sun,self.sky.ts.from_datetime(midnight),
            self.sky.ts.from_datetime(midnight+timedelta(days=1)),horizon_degrees=MODELS[model])
        if len(sunset)!=1 or not bool(found[0]):
            raise Unsupported("missing_or_ambiguous_sunset")
        return DayWindows(day,self.sky.sunrise(day,model),aware(sunset[0].utc_datetime()),
                          self.sky.sunrise(day+timedelta(days=1),model))

    def search(self, name, tradition, first, end, *, evidence=None):
        rule=RULES.get((name,tradition))
        if (rule is None or type(first) is not date or type(end) is not date
                or not date(1901,1,1)<=first<end<=date(2100,1,1) or not 2<=(end-first).days<=5):
            raise Unsupported("unsupported_observance_profile_or_range")
        left=datetime.combine(first-timedelta(days=2),time(),DELHI)
        right=datetime.combine(end+timedelta(days=2),time(),DELHI)
        transitions=self.sky.transitions(left,right)
        spans=[]
        for a,b in zip(transitions,transitions[1:]):
            if a["ordinal"] not in rule.ordinals:
                continue
            lower,upper=(datetime.fromisoformat(item["at"]) for item in (a,b))
            label=self.labels.label_at(lower+(upper-lower)/2,a["ordinal"],"purnimanta")
            if not label["supported"]:
                return Observance(None,"unqualified_observance_month")
            spans.append(LunarInterval(lower,upper,a["ordinal"],label["month"],label["intercalation"]))
        results=[evaluate(rule,tuple(self._geometry(first+timedelta(days=n),model)
                                     for n in range((end-first).days)),spans,evidence=evidence)
                 for model in GUARDED_MODELS]
        if results[0]!=results[1]:
            return Observance(None,"observance_sun_models_disagree")
        return results[0]

    def makara_on(self, transit_day):
        if type(transit_day) is not date or not 1901<=transit_day.year<=2099:
            raise Unsupported("unsupported_solar_observance_range")
        start=datetime.combine(transit_day,time(),DELHI)
        rows=LahiriHypothesis(self.sky).solar_ingresses(start,start+timedelta(days=1))
        rows=[row for row in rows if row["sign"]==9]
        if len(rows)!=1:
            return Observance(None,"unqualified_solar_ingress")
        instant=datetime.fromisoformat(rows[0]["at"])
        evaluated=[daylight_ingress(self._geometry(transit_day,model),"makara",instant) for model in GUARDED_MODELS]
        return evaluated[0] if evaluated[0]==evaluated[1] else Observance(None,"observance_sun_models_disagree")
