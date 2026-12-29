#!/usr/bin/env python3
"""Prepare the lunar calendar of one year: refresh-lunar-calendar.py YEAR FOLDER

Offline, about one minute. It touches no database and publishes nothing. FOLDER is a new private folder outside the repository.
It uses the reviewed engine, scope and guards unchanged:
 1. builds the clean astronomy environment from the pinned wheels (ASSETS, default ~/dincharya-public-astro-assets);
 2. generates the previous period again: it must equal the reviewed inventory byte for byte;
 3. generates the year twice: both must be equal; FOLDER/bundle has the 120 files for the publisher;
 4. checks the rows and the boundary between the periods, and writes docs/evidence/forecast-YEAR/inventory.json.
Then it prints the dates that stay withheld. docs/engineering/CALENDAR-REFRESH.md has the whole procedure.
"""
from collections import Counter
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path(os.environ.get("ASSETS", Path.home() / "dincharya-public-astro-assets"))
RULES = [f"{convention}-{ordinal:02d}" for convention in ("amanta", "purnimanta") for ordinal in range(1, 31)]
TITHI = ("Pratipada Dwitiya Tritiya Chaturthi Panchami Shashthi Saptami Ashtami Navami Dashami Ekadashi Dwadashi Trayodashi "
         "Chaturdashi Purnima").split()
WHY = {"skipped": "no sunrise falls in it", "repeated": "two sunrises fall in it", "guarded": "it changes within 5 minutes of sunrise"}


def need(condition, reason):
    if not condition:
        raise SystemExit("STOP: " + reason)


def previous(year, root=ROOT):
    """The newest reviewed inventory before `year`. Its period must end where the year begins."""
    found = sorted(p for p in (root / "docs/evidence").glob("forecast-*/inventory.json") if p.parent.name < f"forecast-{year}")
    need(found, "no earlier inventory")
    record = json.loads(found[-1].read_bytes())
    need(record["window"]["end_exclusive"] == f"{year}-01-01", f"the reviewed calendar ends on {record['window']['end_exclusive']}, not at the start of {year}")
    return record


def environment(folder):
    """A fresh interpreter with the pinned wheels only. The generator checks every installed byte again."""
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", folder], check=True)
    python = folder / "bin/python"
    site = subprocess.run([python, "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"], check=True, capture_output=True, text=True)
    wheels = [ASSETS / "wheels" / name for name in json.loads((ROOT / "docs/evidence/algorithm/scope.json").read_bytes())["dependency_sha256"]]
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-index", "--no-deps", "--no-compile", "--target", site.stdout.strip(), *wheels],
                   check=True)
    return python


def generate(python, target, first, end):
    subprocess.run([python, "-B", "tests/calendar_publication_inventory.py", target, ASSETS / "de440s.bsp", ASSETS / "wheels", first, end], cwd=ROOT,
                   check=True, env={"PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": ".:tests", "OPENBLAS_NUM_THREADS": "1"})
    return {path.name: path.read_bytes() for path in sorted(target.iterdir())}


def digests(files):
    return {name: sha256(raw).hexdigest() for name, raw in files.items()}


def rows(files, rule):
    return json.loads(files[f"{rule}.profile"])["forecasts"]


def boundary(old, new):
    """Every rule goes on from the old period: no lunar date is on both sides and none is missing between them."""
    for rule in RULES:
        before, after = rows(old, rule), rows(new, rule)
        need(after[0]["cycle"] - before[-1]["cycle"] == 1 and before[-1]["anchor"] < after[0]["anchor"], f"{rule}: the periods do not join")


def inventory(files, record, first, end, checks):
    """The evidence record in the shape of the earlier one, with the withheld dates named."""
    need(set(files) == {f"{rule}.{kind}" for rule in RULES for kind in ("profile", "qualification")}, "not exactly 120 files")
    every = [(rule, row) for rule in RULES for row in rows(files, rule)]
    margins = [row["margin_seconds"] for _, row in every if row["day"]]
    need(all((row["day"] is None) == (row["status"] != "selected") for _, row in every) and {r["status"] for _, r in every} <= {"selected", *WHY},
         "an unexpected kind of row")
    need(min(margins) > 300, "a date inside the sunrise guard")
    days = [row["day"] for _, row in every if row["day"]]
    held = {name: [[row["anchor"], int(rule[-2:]), row["status"]] for rule, row in every if row["day"] is None and rule.startswith(name)]
            for name in ("amanta", "purnimanta")}
    need(held["amanta"] == held["purnimanta"], "the two month namings withhold different dates")
    scope = json.loads(files["amanta-01.qualification"])
    need(scope["source_sha256"] == record["scope_sha256"] and scope["engine_sha256"] == record["engine_sha256"], "another engine or scope")
    return dict(record, cross_checks=checks, files=digests(files), first_day=min(days), last_day=max(days), min_margin_seconds=min(margins),
                outcomes=dict(Counter(row["status"] for _, row in every)), withheld=sorted(held["amanta"]),
                window=dict(first=first, end_exclusive=end, previous_end_exclusive=record["window"]["end_exclusive"]))


def named(held):
    return [f"{day}  {'Shukla' if ordinal <= 15 else 'Krishna'} {'Amavasya' if ordinal == 30 else TITHI[(ordinal - 1) % 15]}: {WHY[why]}"
            for day, ordinal, why in held]


def main(year, folder):
    os.umask(0o077)
    first, end = f"{year}-01-01", f"{year + 1}-01-01"
    record, target = previous(year), ROOT / f"docs/evidence/forecast-{year}/inventory.json"
    need(not folder.exists() and not folder.resolve().is_relative_to(ROOT), "FOLDER must be new and outside the repository")
    folder.mkdir()
    python = environment(folder / "astro")
    old = generate(python, folder / "previous", record["window"]["first"], first)
    need(digests(old) == record["files"], "the previous period is not reproduced: engine or data changed")
    print("ok the reviewed previous period is reproduced byte for byte", flush=True)
    new = generate(python, folder / "bundle", first, end)
    need(new == generate(python, folder / "again", first, end), "two runs differ")
    boundary(old, new)
    result = inventory(new, record, first, end, dict(boundary_with_previous_period="every rule continues, no lunar date twice or missing",
                                                     previous_period_reproduced_byte_identical=True, regenerated_byte_identical=True))
    raw = (json.dumps(result, indent=1, sort_keys=True) + "\n").encode()
    need(not target.exists() or target.read_bytes() == raw, f"{target} exists and differs")
    target.parent.mkdir(exist_ok=True, mode=0o755)
    target.write_bytes(raw)
    target.chmod(0o644)
    print(f"ok {year}: {result['outcomes']}, smallest margin {result['min_margin_seconds']} s\nWithheld, no reminder:")
    print(*named(result["withheld"]), f"Files for the publisher: {folder / 'bundle'}\nRecord: {target.relative_to(ROOT)}", sep="\n")


if __name__ == "__main__":
    if len(sys.argv) != 3 or not sys.argv[1].isdigit() or not date.min.year < int(sys.argv[1]) < 2099:
        raise SystemExit(__doc__)
    main(int(sys.argv[1]), Path(sys.argv[2]).absolute())
