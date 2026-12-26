"""Check direct historical Adhika labels and future generic annual/monthly projection."""
from datetime import date, datetime
import json
from pathlib import Path
import sys

from dincharya.lunar_algorithm import open_projector
from dincharya.lunar_persistence import canonical, digest
from lunar_algorithm_rehearsal import SCOPE, SCOPE_SHA, EVIDENCE, rule


def run(kernel, wheel_directory):
    raw=SCOPE.read_bytes()
    wheels={name:wheel_directory/name for name in json.loads(raw)["dependency_sha256"]}
    evidence={name:Path(path).read_bytes() for name,path in EVIDENCE.items()}
    results=[]
    with open_projector(raw,expected_sha256=SCOPE_SHA,evidence=evidence,kernel=kernel,wheels=wheels) as engine:
        for convention in ("amanta","purnimanta"):
            for ordinal, instant in ((7,"2023-07-25T00:30:00+00:00"),(25,"2023-08-10T00:30:00+00:00")):
                found=engine.derive(datetime.fromisoformat(instant),basis="instant",convention=convention,repeated="review")
                assert found==rule(ordinal,convention,month="shravana",intercalation="adhika",basis="instant")
                results.append(dict(kind="historical_direct_label",instant=instant,rule=found))
            first,end=date(2031,8,1),date(2031,10,15)
            selected=[]
            for ordinal in (7,10,11,12,25,26):
                monthly=rule(ordinal,convention,intercalation="adhika")
                rows=engine.forecast(monthly,first,end)
                if not any(item["day"] for item in rows):
                    continue
                assert len(rows)==1 and rows[0]["intercalation"]=="adhika"
                annual=rule(ordinal,convention,month=rows[0]["month"],intercalation="adhika")
                assert engine.forecast(annual,first,end)==rows
                ordinary=engine.forecast(rule(ordinal,convention,intercalation="ordinary"),first,end)
                assert all(item["cycle"]!=rows[0]["cycle"] for item in ordinary)
                profile,receipt=engine.prepare(annual,first,end,as_of=first)
                assert json.loads(receipt)["evidence"]=="algorithm"
                selected.append(dict(rule=annual,rows=rows,profile_sha256=digest(profile),receipt_sha256=digest(receipt)))
            assert any(x["rule"]["ordinal"]<=15 for x in selected) and any(x["rule"]["ordinal"]>15 for x in selected)
            results.extend(dict(kind="future_algorithm_only",**item) for item in selected)
    return results


if __name__=="__main__":
    print(canonical(run(*(Path(p) for p in sys.argv[1:]))))
