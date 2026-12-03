"""Generate the same public, pinned algorithm profiles as the parked incident."""
from datetime import date
import json
from pathlib import Path
import sys

from lunar_algorithm_rehearsal import SCOPE,SCOPE_SHA,EVIDENCE,rule
from dincharya.lunar_algorithm import open_projector


def main(target, kernel, wheel_directory):
    target.mkdir(mode=0o700)
    scope=SCOPE.read_bytes()
    wheels={name:wheel_directory/name for name in json.loads(scope)["dependency_sha256"]}
    evidence={name:Path(path).read_bytes() for name,path in EVIDENCE.items()}
    first,end=date(2026,12,4),date(2027,3,16)
    with open_projector(scope,expected_sha256=SCOPE_SHA,evidence=evidence,kernel=kernel,wheels=wheels) as engine:
        for convention in ("amanta","purnimanta"):
            for ordinal in range(1,31):
                p,q=engine.prepare(rule(ordinal,convention),first,end,as_of=first)
                (target/f"{convention}-{ordinal:02d}.profile").write_bytes(p)
                (target/f"{convention}-{ordinal:02d}.qualification").write_bytes(q)


if __name__=="__main__":
    main(*map(Path,sys.argv[1:]))
