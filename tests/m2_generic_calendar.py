"""Independent grid qualification and guarded generic projection. Exact public inputs only."""
from bisect import bisect_right
from collections import Counter
from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
import statistics
import sys
import sysconfig

REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[sys.argv[1],str(REPO)]
sys.path.extend([sysconfig.get_path("purelib"),sysconfig.get_path("platlib")])

from prototypes.panchang.astronomy import Astronomy, DELHI, Unsupported
from prototypes.panchang.guarded import MODELS
from prototypes.panchang.projection import LunarProjector
from prototypes.panchang.recurrence import DATE_GUARD_SECONDS, MONTHS, LunarRule, RecurrenceResearch

SOURCE=REPO/"prototypes/panchang/published-calendar-grid.json"
ROUNDING=60


def at(day, minutes=0):
    return datetime.combine(date.fromisoformat(day),time(),DELHI)+timedelta(minutes=minutes)


def scan(sky, first_day, last_day):
    first=at(first_day)-timedelta(days=3)
    last=at(last_day)+timedelta(days=4)
    records=sky._transitions(first,last)
    return [datetime.fromisoformat(row["at"]) for row in records],[row["ordinal"] for row in records]


def measure(times, ordinals, instant):
    n=bisect_right(times,instant)
    assert 0<n<len(times)
    margin=min((instant-times[n-1]).total_seconds(),(times[n]-instant).total_seconds())
    return ordinals[n-1],margin


def pac(sky, edition):
    rows=edition["rows"]
    times,ordinals=scan(sky,rows[0][0],rows[-1][0])
    dates_by_ordinal={n:[t for t,value in zip(times,ordinals,strict=True) if n==value] for n in range(1,31)}
    evaluator=RecurrenceResearch(sky)
    ages=[]
    comparisons=Counter()
    observations=set()
    disagreements=[]
    for day,dawn,n,month,kind,edges in rows:
        instant=at(day,dawn)
        expected=measure(times,ordinals,instant)
        for entering,ending in edges:
            observed=at(day,ending)
            error=min(abs((t-observed).total_seconds()) for t in dates_by_ordinal[entering])
            ages.append(error)
            assert error<6*3600,(day,entering,"unmatched geocentric boundary")
        if expected[1]<=DATE_GUARD_SECONDS+ROUNDING:
            comparisons["guarded"]+=1
            continue
        if expected[0]!=n:
            disagreements.append(("ordinal",day,n,expected[0],round(expected[1])))
            continue
        try:
            got=evaluator.label_at(instant,n,"amanta")
        except Unsupported:
            comparisons["guarded"]+=1
            continue
        if (got["month"],got["intercalation"])!=(month,kind):
            disagreements.append(("month",day,month,kind,got["month"],got["intercalation"]))
            continue
        comparisons["matched"]+=1
        observations.add((month,kind,n))
    result=dict(role=edition["role"],comparisons=dict(comparisons),differences=disagreements,
        ordinals=len({row[2] for row in observations}),ordinary_months=len({r[0] for r in observations if r[1]=="ordinary"}),
        adhika_observations=len({r for r in observations if r[1]=="adhika"}),transitions=len(ages),
        median_seconds=round(statistics.median(ages),3),maximum_seconds=round(max(ages),3),
        over_90s=sum(seconds>90 for seconds in ages))
    return result


def delhi(sky,edition):
    rows=edition["rows"]
    times,ordinals=scan(sky,rows[0][0],rows[-1][0])
    comparisons=Counter()
    differences=[]
    for day,clock,n in rows:
        civil=date.fromisoformat(day)
        hour,minute=map(int,clock.split(":"))
        dawns=[at(day,hour*60+minute),*(sky.sunrise(civil,model) for model in MODELS)]
        got=[measure(times,ordinals,instant) for instant in dawns]
        if any(m<=DATE_GUARD_SECONDS+ROUNDING for _,m in got):
            comparisons["guarded"]+=1
        elif all(a==n for a,_ in got):
            comparisons["matched"]+=1
        else:
            differences.append([day,n,[a for a,_ in got]])
    return dict(role=edition["role"],comparisons=dict(comparisons),differences=differences)


def demonstrate(sky, editions):
    direct=tuple((day,n) for day,_,n in editions[2]["rows"])
    ends=tuple((n,at(day,minute).isoformat())
               for e in editions[:2] for day,_,_,_,_,edges in e["rows"] for n,minute in edges)
    projector=LunarProjector(sky,civil_references=direct,transition_references=ends)
    first,end=date(2023,4,1),date(2024,4,1)
    counts=Counter()
    months=set()
    for convention in ("amanta","purnimanta"):
        for ordinal in range(1,31):
            rule=LunarRule("shukla" if ordinal<=15 else "krishna",(ordinal-1)%15+1,"both",convention)
            result=projector.monthly(rule,first,end)
            keys=[row.calendar_key for row in result.candidates]
            assert len(keys)==len(set(keys))
            for row in result.candidates:
                identity=json.loads(row.calendar_key)
                assert identity["tithi"]==rule.tithi and identity["paksha"]==rule.paksha
                assert identity["convention"]==convention and first<=row.anchor<end
                if row.date is None:
                    counts[row.reason]+=1
                else:
                    assert row.minimum_margin_seconds>DATE_GUARD_SECONDS
                    counts["selected"]+=1
                    months.add((convention,identity["month"]))
    assert {m for _,m in months}==set(MONTHS) and len(months)==24
    assert counts["skipped_at_sunrise"] and counts["repeated_requires_policy"] and counts["boundary_uncertainty"]

    # A public synthetic event instant in the 2023 intercalary period. With
    # no Adhika Shravana in 2024 it yields zero, never an ordinary substitute.
    birth=projector.from_birth(at("2023-08-10",9*60),basis="instant",convention="purnimanta")
    assert (birth.month,birth.intercalation,birth.ordinal)==("shravana","adhika",25)
    assert projector.annual(birth,2023).candidates[0].date==date(2023,8,10)
    assert projector.annual(birth,2024).candidates==()

    repeated=LunarRule("shukla",12,"ordinary","purnimanta")
    a,b,c=date(2023,4,1),date(2023,4,3),date(2023,4,5)
    both=projector.monthly(repeated,a,c).candidates
    assert both==projector.monthly(repeated,a,b).candidates+projector.monthly(repeated,b,c).candidates
    assert len(both)==1 and both[0].date is None
    from dataclasses import replace
    for policy,expected in (("first",date(2023,4,2)),("last",date(2023,4,3))):
        selected=projector.monthly(replace(repeated,repeated=policy),a,c).candidates[0]
        assert selected.date==expected and selected.calendar_key==both[0].calendar_key
    ordinary=projector.from_birth(at("2025-11-14",10*60),basis="instant",convention="purnimanta")
    prior=json.loads(SOURCE.with_name("personal-annual-references.json").read_bytes())["rows"]
    for row in prior:
        forecast=projector.annual(ordinary,row["year"]).candidates
        assert [c.date.isoformat() for c in forecast if c.date]==[row["selected"]]
    dashami=json.loads(SOURCE.with_name("monthly-dashami-projection.json").read_bytes())["rows"]
    epochs=json.loads(SOURCE.with_name("monthly-dashami-references.json").read_bytes())["years"]
    edges=tuple((n,point) for epoch in epochs for span in epoch["intervals"]
                for n,point in zip((25,26),span,strict=True))
    prior_monthly=LunarProjector(sky,transition_references=edges)
    for year in (2027,2028):
        for convention in ("amanta","purnimanta"):
            rule=LunarRule("krishna",10,"ordinary",convention)
            forecast=prior_monthly.monthly(rule,date(year,1,1),date(year+1,1,1)).candidates
            projected=[[convention,c.date.isoformat(),json.loads(c.calendar_key)["lunation_cycle"]]
                       for c in forecast if c.date]
            expected=[r for r in dashami if r[0]==convention and r[1].startswith(str(year))]
            assert projected==expected
    try:
        projector.from_birth(at("1983-01-25",11*60),basis="instant")
    except Unsupported:
        pass
    else:
        raise AssertionError("exceptional month allowed as a birth basis")
    try:
        projector.from_birth(at("2023-08-10"),basis="local-midnight")
    except Unsupported:
        pass
    else:
        raise AssertionError("invalid event basis was accepted")
    print("PARAMETERIZED",json.dumps(dict(candidates=counts,complete_month_convention_pairs=len(months)),sort_keys=True))


def main():
    editions=json.loads(SOURCE.read_bytes())["editions"]
    with Astronomy(Path(sys.argv[2])) as sky:
        results=[pac(sky,e) for e in editions[:2]]+[delhi(sky,editions[2])]
        for outcome in results:
            print("REFERENCE",json.dumps(outcome,sort_keys=True),flush=True)
        demonstrate(sky,editions)
        assert len(editions[0]["rows"])==365 and len(editions[1]["rows"])==366 and len(editions[2]["rows"])==365
        assert all(r["ordinals"]==30 and r["ordinary_months"]==12 for r in results[:2])
        assert results[0]["differences"]==[("ordinal","2023-12-27",1,16,2207)]
        assert not results[1]["differences"] and not results[2]["differences"]
        print("WITHHELD publication: exact known PAC disagreement remains recorded outside the guard")


if __name__=="__main__":
    main()
