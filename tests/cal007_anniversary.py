"""Independent historical- and sunrise-based named month anniversary coverage."""
import argparse
from bisect import bisect_right
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

from cal004b_inventory import AS_OF, IST, MODELS, encoded, require, stamp
from cal005a_batch import Timing, write
from cal005a_inventory import DIAGNOSTIC, GUARD, _ENGINE_ROOT, distance_band, edge_band
from cal006_inventory import EXTENDED_END, FIRST, publications
from dincharya.lunar_offline_batch import verified_batch
from dincharya.lunar_persistence import digest, engine_digest
from prototypes.panchang.reference_extraction import read_pinned


EVENTS = (datetime(2026,1,2,12,tzinfo=IST),datetime(2026,1,10,12,tzinfo=IST))
ADHIKA_EVENT = datetime(2026,5,26,12,tzinfo=IST)
HISTORICAL = ("EnglishRP2526.zip","delhi-2026-01.html","delhi-2026-02.html","delhi-2026-05.html")


def add_historical_sources(publisher, manifest, public):
    fixture = json.loads((_ENGINE_ROOT/"independent-calendar-references.json").read_bytes())
    entries={item["file"]:item for item in json.loads(manifest)["sources"]}
    extra={item["edition"]:item for item in fixture["sources"]}
    additions=[]
    for name in HISTORICAL:
        meta=entries[name]
        fact=extra[meta["edition"]]
        read_pinned(public/name,meta["sha256"])
        require(meta["sha256"]==fact["sha256"],"historical publisher identity differs")
        additions.append(fact["extraction"])
    from cal005a_inventory import index
    source,*grids=additions
    require(date.fromisoformat(source["end"])==publisher.pac_first,"historical PAC seasons do not join")
    for grid in grids:
        block=index(grid["rows"])
        require(not (block.keys() & publisher.local.keys()),"duplicate historical Delhi sunrise")
        publisher.local.update(block)
    extended=index(source["rows"])
    require(not (extended.keys() & publisher.pac.keys()),"duplicate historical PAC day")
    publisher.pac.update(extended)
    publisher.pac_first=date.fromisoformat(source["first"])
    publisher.edges=sorted([*((stamp(day, minute), n) for day,row in extended.items() for n,minute in row[4]),
                            *publisher.edges])
    publisher.times=[at for at,_ in publisher.edges]
    publisher.new_moons=[at for at,n in publisher.edges if n==1]
    return [{k:entries[name][k] for k in ("file","url","sha256")} for name in HISTORICAL]


def event_basis(publisher, event, basis, convention, *, intercalation="ordinary"):
    require(event.utcoffset() is not None and basis in ("instant","sunrise"),"choose an explicit historical event basis")
    day=event.astimezone(IST).date()
    dawn, ordinal=publisher.sunrise(day)
    at=dawn if basis=="sunrise" else event
    band=edge_band(at) if basis=="sunrise" else (at,at)
    i=bisect_right(publisher.times,at)-1
    require(0<=i<len(publisher.edges)-1,"historical event lacks transition coverage")
    start,observed=publisher.edges[i]
    finish,after=publisher.edges[i+1]
    require(after==observed%30+1,"historical event lacks consecutive transition evidence")
    require(edge_band(start)[1]<band[0] and band[1]<edge_band(finish)[0]
            and min(distance_band(band,edge_band(edge))[0] for edge in (start,finish))>GUARD,
            "historical observation is ambiguous within the sunrise guard")
    require(basis!="sunrise" or ordinal==observed,"Delhi sunrise Tithi conflicts with PAC")
    month,cycle=publisher.identity(observed,start,finish,convention,intercalation=intercalation)
    return dict(rule=dict(frequency="annual",ordinal=observed,month=month,convention=convention,
                          intercalation=intercalation,repeated="review",birth_basis=basis),
                bounds=[start.isoformat(),finish.isoformat()],historical_cycle=cycle,
                observation_band=[when.isoformat() for when in band])


def inputs(public, source):
    manifest, pins, publisher=publications(public,source)
    more=add_historical_sources(publisher,manifest,public)
    cases, research = [], []
    known={}
    for convention in ("amanta","purnimanta"):
        rows=publisher.derive_window(FIRST,EXTENDED_END,convention)
        for mode in ("instant","sunrise"):
            for event in EVENTS:
                observed=event_basis(publisher,event,mode,convention)
                rule=observed["rule"]
                intervals=rows[rule["ordinal"]]
                require(not any(item.blocker for item in intervals),"annual evidence has unresolved target phase")
                matching=tuple(item for item in intervals if item.row["month"]==rule["month"])
                require(len(matching)==1 and matching[0].row["day"] is not None,"annual window lacks one selected match")
                require(matching[0].row["cycle"]>observed["historical_cycle"],"future occurrence reused historical identity")
                key=f"{event.date()}-{convention}-{mode}"
                known[key]=matching
                cases.append(dict(case=key,event=event.isoformat(),historical=observed,outcomes=[item.row for item in matching]))
            research.append(dict(case=f"adhika-{convention}-{mode}",event=ADHIKA_EVENT.isoformat(),
                                 historical=event_basis(publisher,ADHIKA_EVENT,mode,convention,intercalation="adhika"),
                                 disposition="historical_only_no_independent_future_window"))
    scope=dict(engine_sha256=engine_digest(_ENGINE_ROOT),source_sha256=digest(manifest),
               location="delhi",timezone="Asia/Kolkata",guard_seconds=GUARD,publisher_seconds=DIAGNOSTIC)
    entries=[dict(rule=c["historical"]["rule"],first=FIRST.isoformat(),end=EXTENDED_END.isoformat(),
                  evidence="direct") for c in cases]
    return manifest,dict(version=1,**scope,entries=entries),dict(
        version=1, source_artifacts=[{k:p[k] for k in ("file","url","sha256")} for p in pins]+more,
        cases=cases, research=research), known


def compare_historical(astronomy, row):
    from prototypes.panchang.projection import LunarProjector
    expected=row["historical"]["rule"]
    event=datetime.fromisoformat(row["event"])
    actual=LunarProjector(astronomy).from_birth(event,basis=expected["birth_basis"],convention=expected["convention"])
    require((actual.ordinal,actual.month,actual.intercalation)==
            (expected["ordinal"],expected["month"],expected["intercalation"]),
            "astronomy disagrees with independent historical rule")
    published=[datetime.fromisoformat(x) for x in row["historical"]["bounds"]]
    low,high=[datetime.fromisoformat(x) for x in row["historical"]["observation_band"]]
    at=[event] if expected["birth_basis"]=="instant" else [astronomy.sunrise(event.date(),m) for m in MODELS]
    observed=(min(low,*at),max(high,*at))
    for when in at:
        computed=astronomy.tithi_interval(when)
        for edge,pub in zip(("start","end"),published,strict=True):
            actual_edge=datetime.fromisoformat(computed[edge])
            require(abs((actual_edge-pub).total_seconds())<=DIAGNOSTIC,"historical endpoint outside publisher diagnostic")
            left,right=edge_band(pub)
            require(distance_band(observed,(min(left,actual_edge),max(right,actual_edge)))[0]>GUARD,
                    "combined historical hypotheses approach the transition guard")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase",choices=("inventory","candidate","qualify"))
    for name in ("public","supplementary","wheels","output"):
        ap.add_argument(name,type=Path)
    a=ap.parse_args()
    manifest,coverage,independent,intervals=inputs(a.public,a.supplementary)
    if a.phase=="inventory":
        write(a.output/"coverage.json",coverage)
        write(a.output/"independent.json",independent)
        return
    for name,data in (("coverage",coverage),("independent",independent)):
        require((a.output/f"{name}.json").read_bytes()==encoded(data),"independent annual input has changed")
    pins=json.loads((_ENGINE_ROOT/"ephemeris.json").read_bytes())
    wires=encoded(coverage)
    results=[]
    with verified_batch(kernel=a.public/pins["filename"],wheels={w["filename"]:a.wheels/w["filename"] for w in pins["wheel_artifacts"]},
                        coverage=wires,coverage_digest=digest(wires),source_manifest=manifest,as_of=AS_OF) as (astro,prepare,qualify):
        timing=Timing(astro,FIRST,EXTENDED_END) if a.phase=="qualify" else None
        for row in independent["research"]:
            compare_historical(astro,row)
        for row, entry in zip(independent["cases"],coverage["entries"],strict=True):
            compare_historical(astro,row)
            case=row["case"]
            candidate_path=a.output/f"{case}.candidate.json"
            if a.phase=="candidate":
                raw,_=prepare(entry["rule"],FIRST,EXTENDED_END)
                with candidate_path.open("xb") as f:
                    f.write(raw)
                continue
            residual=max(timing.check(o) for o in intervals[case])
            bound={k:v for k,v in coverage.items() if k not in ("entries",)}
            inventory=encoded(dict(version=1,evidence="direct",outcomes=row["outcomes"],
                scope=dict(**bound,**{k:v for k,v in entry.items() if k!="evidence"},
                           sunrise_models=MODELS,coverage_sha256=digest(wires))))
            candidate=candidate_path.read_bytes()
            profile,receipt=qualify(candidate,inventory,candidate_digest=sha256(candidate).hexdigest(),
                                    inventory_digest=digest(inventory))
            (a.output/f"{case}.receipt.json").write_bytes(receipt)
            results.append(dict(case=case,profile_sha256=digest(profile),receipt_sha256=digest(receipt),
                                inventory_sha256=digest(inventory),max_endpoint_residual_seconds=round(residual,3)))
    if a.phase=="qualify":
        write(a.output/"matrix.json",dict(version=1,results=results,coverage_sha256=digest(wires),
                                         independent_input_sha256=digest(encoded(independent))))


if __name__=="__main__":
    main()
