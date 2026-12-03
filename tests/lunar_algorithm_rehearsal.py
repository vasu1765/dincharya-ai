"""Focused pinned real astronomy qualification rehearsal, no database or network."""
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
import json
import sys

from dincharya.lunar_algorithm import open_projector
from dincharya.lunar_persistence import canonical, digest

SCOPE = Path("docs/evidence/algorithm/scope.json")
SCOPE_SHA = "c42d4cdfed7ffa8a3bf795a4272d2cea59f1a8d80aa5d65b9db77056e6de2f49"
EVIDENCE = {
    "oc001":"docs/OC001_CALENDAR_QUALIFICATION.md",
    "cal005a":"docs/evidence/cal005a/matrix.json",
    "cal006":"docs/evidence/cal006/matrix.json",
    "cal007":"docs/evidence/cal007/matrix.json",
    "month_holdouts":"prototypes/panchang/month-references.json",
}


def rule(ordinal, convention, *, month=None, intercalation="ordinary", repeated="review", basis="explicit_rule"):
    return dict(frequency="annual" if month else "monthly",ordinal=ordinal,month=month,convention=convention,
                intercalation=intercalation,repeated=repeated,birth_basis=basis)


def run(kernel, wheel_directory):
    raw = SCOPE.read_bytes()
    wheels = {name:wheel_directory/name for name in json.loads(raw)["dependency_sha256"]}
    evidence = {name:Path(path).read_bytes() for name,path in EVIDENCE.items()}
    rows = []
    with open_projector(raw,expected_sha256=SCOPE_SHA,evidence=evidence,kernel=kernel,wheels=wheels) as engine:
        def measure(spec, first, end, case):
            profile, qualification = engine.prepare(spec,first,end,as_of=first)
            q = json.loads(qualification)
            assert q["evidence"]=="algorithm" and q["profile_sha256"]==digest(profile) and "inventory_sha256" not in q
            forecasts = json.loads(profile)["forecasts"]
            assert all(row["margin_seconds"] is None or row["margin_seconds"]>300 for row in forecasts)
            rows.append(dict(case=case,rule=spec,first=str(first),end=str(end),profile_sha256=digest(profile),
                             qualification_sha256=digest(qualification),status=dict(Counter(row["status"] for row in forecasts))))
            return forecasts

        # Use pinned historical month observations. Instants are invented test fixtures.
        instant = datetime(2026,1,10,6,30,tzinfo=timezone.utc)
        for convention, expected_month in (("amanta","pausha"),("purnimanta","magha")):
            at_birth = engine.derive(instant,basis="instant",convention=convention,repeated="review")
            at_dawn = engine.derive(instant,basis="sunrise",convention=convention,repeated="review")
            assert (at_birth["ordinal"],at_birth["month"],at_dawn["ordinal"],at_dawn["month"]) == (
                    23,expected_month,22,expected_month)
            for spec, expected_day in ((at_birth,"2027-01-29"),(at_dawn,"2027-01-28")):
                historic = measure(spec,date(2027,1,1),date(2027,3,29),"CAL-007 held-out mapping")
                assert [row["day"] for row in historic if row["day"]] == [expected_day]
                measure(spec,date(2044,1,1),date(2044,3,23),"2044 named recurrence")
        for convention in ("amanta","purnimanta"):
            historical_adhika = engine.derive(datetime(2026,5,26,6,30,tzinfo=timezone.utc),basis="sunrise",
                                              convention=convention,repeated="review")
            assert (historical_adhika["ordinal"],historical_adhika["month"],historical_adhika["intercalation"]) == (11,"jyeshtha","adhika")
        first,end = date(2031,1,1),date(2031,4,1)
        first_end = date(2031,2,10)
        for convention in ("amanta","purnimanta"):
            measured = {ordinal:measure(rule(ordinal,convention),first,end,"2031 ordinary monthly")
                        for ordinal in range(1,31)}
            for ordinal in range(1,16):
                selected = lambda records: {r["day"] for r in records if r["day"]}
                assert selected(measured[ordinal]).isdisjoint(selected(measured[ordinal+15]))
            for ordinal in (3,11,22):
                spec=rule(ordinal,convention)
                left = engine.forecast(spec,first,first_end)
                right = engine.forecast(spec,first_end,end)
                assert left+right == engine.forecast(spec,first,end)
                assert len(left+right)==len(measured[ordinal])
                rows.append(dict(case="2031 partition stable identity",rule=spec,rows=len(left+right),
                                 forecast_sha256=digest(canonical(left+right).encode("ascii"))))
            spec=rule(11,convention,intercalation="adhika")
            future=engine.forecast(spec,date(2031,1,1),date(2032,1,1))
            assert future and all(row["intercalation"]=="adhika" for row in future)
            rows.append(dict(case="2031 intercalary structure",rule=spec,rows=future))
    return rows


if __name__ == "__main__":
    print(canonical(run(*(Path(p) for p in sys.argv[1:]))))
