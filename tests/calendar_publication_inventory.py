"""Generate pinned algorithm profiles for one bounded forecast window.

Without a window this reproduces the parked incident inventory [2026-12-04, 2027-03-16). A refresh passes an
explicit half-open window (at most 366 days, see docs/M2_PANCHANG_FORECAST_REFRESH.md).
"""
from datetime import date
import json
from pathlib import Path
import sys

from lunar_algorithm_rehearsal import SCOPE,SCOPE_SHA,EVIDENCE,rule
from dincharya.lunar_algorithm import open_projector


INCIDENT_WINDOW = (date(2026,12,4), date(2027,3,16))


def main(target, kernel, wheel_directory, first=None, end=None):
    target.mkdir(mode=0o700)
    scope=SCOPE.read_bytes()
    wheels={name:wheel_directory/name for name in json.loads(scope)["dependency_sha256"]}
    evidence={name:Path(path).read_bytes() for name,path in EVIDENCE.items()}
    first,end=(date.fromisoformat(first),date.fromisoformat(end)) if first else INCIDENT_WINDOW
    with open_projector(scope,expected_sha256=SCOPE_SHA,evidence=evidence,kernel=kernel,wheels=wheels) as engine:
        for convention in ("amanta","purnimanta"):
            for ordinal in range(1,31):
                p,q=engine.prepare(rule(ordinal,convention),first,end,as_of=first)
                (target/f"{convention}-{ordinal:02d}.profile").write_bytes(p)
                (target/f"{convention}-{ordinal:02d}.qualification").write_bytes(q)


if __name__=="__main__":
    paths, window = sys.argv[1:4], sys.argv[4:]
    if len(paths) != 3 or len(window) not in (0, 2):
        raise SystemExit("usage: calendar_publication_inventory.py TARGET KERNEL WHEELS [FIRST END]")
    main(*map(Path,paths), *window)
