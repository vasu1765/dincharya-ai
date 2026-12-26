"""Algorithm-level whole-window assessment against published tithi intervals."""
from collections import Counter
from datetime import date, datetime, timedelta
import json
import re
from pathlib import Path
import sys
import sysconfig

sys.path[:0]=[sys.argv[1],"/repo"]
sys.path.extend([sysconfig.get_path("purelib"),sysconfig.get_path("platlib")])

from prototypes.panchang.astronomy import Astronomy, DELHI, Unsupported
from prototypes.panchang.guarded import MODELS, REFERENCE_PATH, guarded_occurrence
from prototypes.panchang.recurrence import DATE_GUARD_SECONDS, LunarRule, RecurrenceResearch, logical_key


def classify(dawns, boundaries, lo, hi):
    # Drik shows minute-rounded endpoints. Include one minute of publication
    # uncertainty in addition to the existing operational 300-second guard.
    margin=DATE_GUARD_SECONDS+60
    if any(abs((dawn-edge).total_seconds())<=margin for dawn in dawns for edge in boundaries):
        return "guarded",()
    dates=tuple(dawn.astimezone(DELHI).date().isoformat() for dawn in dawns if lo<=dawn<hi)
    if not dates:
        return "skipped",dates
    if len(dates)>1:
        return "repeated",dates
    return "single",dates


def assess_year(sky, fixture, ordinal):
    year=fixture["year"]
    start,end=date(year,1,1),date(year+1,1,1)
    evaluators=[RecurrenceResearch(sky,model) for model in MODELS]
    comparisons=Counter()
    reported=set()
    discrepancies=[]
    eligible=[]
    month_evidence=set()
    for convention in ("amanta","purnimanta"):
        # No expected dates or month selectors are passed to the algorithm.
        paksha="shukla" if ordinal<=15 else "krishna"
        rule=LunarRule(paksha,(ordinal-1)%15+1,"both",convention)
        rows=[m.preview(rule,start,end)["occurrences"] for m in evaluators]
        assert len(rows[0])==len(rows[1])==len(fixture["intervals"]), (year,convention,[len(a) for a in rows])
        identities=set()
        for sample,(left,right) in zip(fixture["intervals"],zip(*rows,strict=True),strict=True):
            lo,hi=map(datetime.fromisoformat,sample)
            first=lo.astimezone(DELHI).date()
            days=(hi.astimezone(DELHI).date()-first).days+1
            model_starts=[datetime.fromisoformat(row["start"]) for row in (left,right)]
            assert all(abs((value-lo).total_seconds())<86400 for value in model_starts)
            boundaries=[lo,hi]+[datetime.fromisoformat(row[edge]) for row in (left,right) for edge in ("start","end")]
            outcomes=[classify([sky.sunrise(first+timedelta(days=n),model) for n in range(days)],
                               boundaries,lo,hi) for model in MODELS]
            assert all(row["identity"] and row["identity"]["convention"]==convention for row in (left,right))
            identity=logical_key(left["identity"])
            assert logical_key(right["identity"])==identity and identity not in identities
            identities.add(identity)
            if any(o[0]=="guarded" for o in outcomes):
                comparisons["guarded"]+=1
                reported.add(first.isoformat())
                continue
            if outcomes[0]!=outcomes[1] or any(tuple(row["sunrise_dates"])!=outcomes[0][1] for row in (left,right)):
                discrepancies.append(first.isoformat())
                continue
            status,dates=outcomes[0]
            if status=="single":
                month_evidence.add((convention,left["identity"]["month"],left["identity"]["intercalation"]))
                assert all(row["selected_date"]==dates[0] for row in (left,right))
                if left["identity"]["intercalation"]=="ordinary":
                    eligible.append([convention,dates[0],left["identity"]["lunation_cycle"]])
            else:
                assert all(row["selected_date"] is None for row in (left,right))
            comparisons[status]+=1
    return dict(year=year,classes=dict(comparisons),guarded=sorted(reported),
                differing_dates=sorted(set(discrepancies)),eligible=eligible,month_evidence=sorted(month_evidence))


def main():
    refs=json.loads(REFERENCE_PATH.with_name("monthly-dashami-references.json").read_bytes())
    with Astronomy(Path(sys.argv[2])) as sky:
        results=[assess_year(sky,fixture,refs["ordinal"]) for fixture in refs["years"]]
        print("Delhi monthly date evidence "+json.dumps(
            [{k:v for k,v in row.items() if k not in ("eligible","month_evidence")} for row in results],sort_keys=True))
        eligible=[item for row in results for item in row["eligible"]]
        if "--list" in sys.argv:
            print("ELIGIBLE "+json.dumps(eligible))
        else:
            expected=json.loads(REFERENCE_PATH.with_name("monthly-dashami-projection.json").read_bytes())
            assert eligible==expected["rows"], "monthly projection register diverged from evidence"
            sql=Path("/repo/database/personal/0009_monthly_dashami.sql").read_text()
            section=sql.split("-- BEGIN GENERATED CALENDAR\n",1)[1].split("-- END GENERATED CALENDAR",1)[0]
            materialized=[[conv,day,int(cycle)] for conv,day,cycle in re.findall(
                r"\('([a-z]+)',DATE '(\d{4}-\d{2}-\d{2})',(\d+)\)",section)]
            assert materialized==eligible,"migration month evidence differs from guarded analysis"
        assert all(not row["differing_dates"] for row in results), "unresolved civil date disagreement"
        assert sum(row["classes"].get("guarded",0) for row in results)>0, "near-sunrise positive control missing"
        assert sum(row["classes"].get("repeated",0) for row in results)>0, "repeated sunrise positive control missing"
        assert sum(row["classes"].get("skipped",0) for row in results)>0, "skipped sunrise positive control missing"
        rule=LunarRule("krishna",10,"adhika","purnimanta","shravana",birth_basis="instant")
        row=guarded_occurrence(sky,rule,date(2023,8,7),date(2023,8,14))
        assert row["selected_date"]=="2023-08-10"
        evaluator=RecurrenceResearch(sky)
        instant=datetime.fromisoformat("2023-08-10T09:00:00+05:30")
        for convention in ("amanta","purnimanta"):
            historical=evaluator.from_birth(instant,basis="instant",convention=convention)
            assert (historical.month,historical.intercalation,historical.ordinal)==("shravana","adhika",25)
    print("PASS whole-window Dashami comparison; Purnimanta/Amanta identities; independently labeled Adhika instant")


if __name__=="__main__":
    main()
