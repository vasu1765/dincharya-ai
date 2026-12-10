#!/usr/bin/env python3
"""Regenerate docs/daily-release.sha256 from the checked-out final release candidate.

Deterministic and offline. Every existing entry keeps its position and its hash is recomputed. Appended in sorted
order:
- the runtime import closure of the existing entries plus the daily entry points, which includes the conflict
  override modules;
- the ordered release migrations e0034 and e0035 with their pins;
- the M2 completion regression and forecast evidence.

Run only on a clean tree at the final commit. Pass --check to verify the recorded file without writing.
"""
import ast
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "docs/daily-release.sha256"
ENTRY_POINTS = ("dincharya/daily_live.py", "dincharya/daily_launcher.py")
RELEASE_FILES = (
    *(f"database/experimental/stage1/migration/{p.name}"
      for p in sorted((ROOT / "database/experimental/stage1/migration").glob("e0034_*.sql"))),
    "database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt",
    *(f"database/experimental/unified/{p.name}" for p in sorted((ROOT / "database/experimental/unified").glob("e0035_*.sql"))),
    "database/experimental/unified/MANIFEST.sha256",
    "tests/test_m2_feedback_regressions.py",
    "tests/test_forecast_inventory_manifest.py",
    "tests/calendar_publication_inventory.py",
    "docs/evidence/forecast-2027/inventory.json",
)


def imports(path):
    found = set()
    for node in ast.walk(ast.parse((ROOT / path).read_text())):
        names = ([node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0
                 else [a.name for a in node.names] if isinstance(node, ast.Import) else [])
        for name in names:
            if name.split(".")[0] in ("dincharya", "prototypes"):
                for candidate in (name.replace(".", "/") + ".py", name.replace(".", "/") + "/__init__.py"):
                    if (ROOT / candidate).is_file():
                        found.add(candidate)
    return found


def closure(start):
    seen, stack = set(), list(start)
    while stack:
        path = stack.pop()
        if path not in seen:
            seen.add(path)
            stack.extend(imports(path) - seen)
    return seen


def render():
    existing = [line.split("  ", 1)[1] for line in MANIFEST.read_text().splitlines()]
    python = [p for p in existing if p.endswith(".py") and p.split("/")[0] in ("dincharya", "prototypes")]
    added = (closure([*python, *ENTRY_POINTS]) | set(RELEASE_FILES)) - set(existing)
    paths = existing + sorted(added)
    for path in paths:
        if not (ROOT / path).is_file():
            raise SystemExit(f"missing release file: {path}")
    return "".join(f"{hashlib.sha256((ROOT / p).read_bytes()).hexdigest()}  {p}\n" for p in paths), sorted(added)


def main():
    if subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True).stdout:
        raise SystemExit("working tree is not clean")
    text, added = render()
    if "--check" in sys.argv[1:]:
        raise SystemExit(0 if MANIFEST.read_text() == text else "release manifest differs from the tree")
    MANIFEST.write_text(text)
    print(f"{len(text.splitlines())} entries, {len(added)} added")


if __name__ == "__main__":
    main()
