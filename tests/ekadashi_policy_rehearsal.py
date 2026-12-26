"""Pinned synthetic calendar rehearsal for two published 2025 Delhi cases."""
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path
import sys

from dincharya.lunar_candidate import _ENGINE_ROOT, _pins
from dincharya.lunar_environment import verify_dependencies


def run(kernel, directory):
    metadata=json.loads((_ENGINE_ROOT/"ephemeris.json").read_bytes())
    wheels={item["filename"]:directory/item["filename"] for item in metadata["wheel_artifacts"]}
    _pins(_ENGINE_ROOT,kernel,wheels)
    verify_dependencies(metadata["dependencies"],wheels)
    from prototypes.panchang.astronomy import Astronomy
    from prototypes.panchang.ekadashi_policy import forecast

    cases=(
        (date(2025,5,7),"smarta",date(2025,5,8),"smarta_clear_sunrise"),
        (date(2025,5,7),"iskcon",date(2025,5,8),"gaudiya_arunodaya_clear"),
        (date(2025,6,5),"smarta",date(2025,6,6),"smarta_clear_sunrise"),
        (date(2025,6,5),"iskcon",None,"dvadasi_exception_requires_review"),
    )
    with Astronomy(kernel) as sky:
        for first,tradition,expected,reason in cases:
            observed=forecast(sky,first,11,tradition)
            if observed.day!=expected or observed.reason!=reason:
                raise AssertionError(f"{tradition} {first} {observed.reason}")
            yield dict(first=first,tradition=tradition,**asdict(observed))


if __name__=="__main__":
    print(json.dumps(list(run(*(Path(p) for p in sys.argv[1:]))),default=str,sort_keys=True,separators=(",",":")))
