"""Validate unselected Shukla slices without adding them to the scheduling register."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys

# The import installs the same verified dependency overlay and CLI parameters
# as the earlier Krishna Dashami whole-window test.
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cloud_lunar_qualification import Astronomy, REFERENCE_PATH, assess_year, classify


def main():
    refs=json.loads(REFERENCE_PATH.with_name("shukla-dashami-references.json").read_bytes())
    with Astronomy(Path(sys.argv[2])) as sky:
        results=[assess_year(sky,fixture,refs["ordinal"]) for fixture in refs["years"]]
    months={tuple(case) for result in results for case in result["month_evidence"]}
    print("Shukla Dashami result "+json.dumps(
        [{k:v for k,v in row.items() if k not in ("eligible","month_evidence")} for row in results],sort_keys=True))
    for convention in ("amanta","purnimanta"):
        names={name for model,name,kind in months if model==convention and kind=="ordinary"}
        adhika={name for model,name,kind in months if model==convention and kind=="adhika"}
        print(convention,"ordinary_months",len(names),"adhika_months",len(adhika))
    assert all(not row["differing_dates"] for row in results), "unresolved Shukla civil-date disagreement"
    assert sum(sum(row["classes"].values()) for row in results)==50
    assert sum(row["classes"].get("repeated",0) for row in results)==2
    assert sum(row["classes"].get("skipped",0) for row in results)==2
    # This public Shukla window yields no guarded samples. Use a separate
    # positive control so the guard still has to reject a near-sunrise interval.
    dawn=datetime.fromisoformat("2027-01-18T07:10:00+05:30")
    lower=dawn-timedelta(minutes=4)
    upper=dawn+timedelta(hours=12)
    assert classify([dawn],(lower,upper),lower,upper)==("guarded",())
    print("PASS independent dates, monthly and named-month identities, and sunrise withholding. Research only.")


if __name__=="__main__":
    main()
