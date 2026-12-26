"""Prepare a review candidate from exact public assets and approved calendar evidence.

This command writes only a new output directory. It never opens PostgreSQL,
downloads assets, installs dependencies, or decides qualification.
"""
import argparse
from datetime import date
import json
from pathlib import Path
from stat import S_IMODE

from dincharya.daily_review import concise
from dincharya.lunar_algorithm import open_projector
from dincharya.lunar_persistence import canonical
from tools.uat.isolated import lunar_fixture as fixture
from lunar_algorithm_rehearsal import EVIDENCE, SCOPE, SCOPE_SHA, rule

REPO = Path(__file__).resolve().parents[1]


def public_assets(root):
    root = Path(root)
    if (not root.is_absolute() or root.resolve() != root or not root.is_dir()
            or S_IMODE(root.stat().st_mode) != 0o700):
        raise ValueError("supply a dedicated absolute mode-0700 public asset directory")
    pins = json.loads((REPO / fixture.KERNEL).read_bytes())
    kernel = root / pins["filename"]
    wheels = {w["filename"]: root / "wheels" / w["filename"] for w in pins["wheel_artifacts"]}
    if set(p.name for p in root.iterdir()) != {kernel.name, "wheels"} or set(p.name for p in (root/"wheels").iterdir()) != set(wheels):
        raise ValueError("public asset directory must contain exactly the seven pinned inputs")
    if kernel.stat().st_size != pins["size_bytes"]:
        raise ValueError("kernel size differs from reviewed pin")
    for path, digest in ((kernel, pins["sha256"]),
                         *((wheels[w["filename"]], w["sha256"]) for w in pins["wheel_artifacts"])):
        if path.resolve() != path or not path.is_file() or fixture.digest(path.read_bytes()) != digest:
            raise ValueError(f"public asset differs from reviewed pin: {path.name}")
    return kernel, wheels


def read_inventory(folder, pins):
    if set(p.name for p in folder.iterdir()) != set(pins) or len(pins) != 120:
        raise ValueError("expected exactly 120 reviewed publication artifacts")
    files = {name: (folder / name).read_bytes() for name in pins}
    if any(fixture.digest(raw) != pins[name] for name, raw in files.items()):
        raise ValueError("publication artifacts differ from reviewed inventory")
    return files


def projector(kernel, wheels):
    raw = (REPO / SCOPE).read_bytes()
    evidence = {key: (REPO / name).read_bytes() for key, name in EVIDENCE.items()}
    return open_projector(raw, expected_sha256=SCOPE_SHA, evidence=evidence, kernel=kernel, wheels=wheels)


def overlap_bundle(engine):
    first, end = map(date.fromisoformat, fixture.OVERLAP)
    return engine.prepare(rule(11, "purnimanta"), first, end, as_of=first)


def prepare_overlap(assets, output):
    kernel, wheels = public_assets(assets)
    with projector(kernel, wheels) as engine:
        bundle = overlap_bundle(engine)
    output.mkdir(mode=0o700)
    for suffix, raw in zip(("profile", "qualification"), bundle, strict=True):
        (output / f"overlap.{suffix}").write_bytes(raw)


def historical_answer(calendar, question):
    from dincharya.historical_panchang import HistoricalPanchang, historical_text, label

    event = historical_text(question)
    value = HistoricalPanchang(calendar).read(event)
    instant = event.clock is not None
    ordinal = value["interval"]["ordinal"] if instant else value["sunrise"]
    months = value["months"] if instant else value.get("sunrise_months", {})
    if not ordinal:
        raise ValueError("historical fixture is withheld by the sunrise guard")
    basis = {name: dict(month=month["month"], intercalation=month["intercalation"],
                        convention=name, paksha="shukla" if ordinal<=15 else "krishna",
                        tithi=(ordinal-1)%15+1, birth_basis="instant" if instant else "sunrise")
             for name, month in months.items() if month}
    return {"text": concise(event, value, label), "context": {
        "day": event.day.isoformat(), "clock": event.clock.isoformat() if instant else None, "basis": basis}}


def prepare(assets, incident_dir, forecast_dir, approved_incident, reviewed_guard, output):
    from tools.uat.isolated.native_lunar import HISTORICAL, BASIS_LOOKUP

    if output.exists() or output.is_symlink():
        raise ValueError("fixture destination must be absent")
    kernel, wheels = public_assets(assets)
    reviewed = fixture.review_pins(fixture.read(REPO, fixture.REVIEW_PINS), REPO)
    incident_raw = approved_incident.read_bytes()
    guard_raw = reviewed_guard.read_bytes()
    if (fixture.digest(incident_raw) != reviewed["incident_inventory_sha256"]
            or fixture.digest(guard_raw) != reviewed["guard_expectation_sha256"]):
        raise ValueError("incident inventory or guarded expectation does not match independent review")
    incident_pins = json.loads(incident_raw)
    forecast_pins = json.loads((REPO / fixture.FORECAST).read_bytes())["files"]
    windows = {"incident": read_inventory(incident_dir, incident_pins),
               "forecast": read_inventory(forecast_dir, forecast_pins)}
    guard = json.loads(guard_raw)
    if (set(guard) != {"basename", "anchor", "selected"} or not guard["selected"]
            or f"forecast/{guard['basename']}" in fixture.load_manifest(REPO)["fixture_profiles"]):
        raise ValueError("independent guard expectation must name a distinct reviewed forecast profile and its dates")
    guard_name = guard["basename"]
    guarded_profile = json.loads(windows["forecast"][f"{guard_name}.profile"])
    if ([f["status"] for f in guarded_profile["forecasts"] if f["anchor"] == guard["anchor"]] != ["guarded"]
            or sorted(f["day"] for f in guarded_profile["forecasts"] if f["day"]) != sorted(guard["selected"])):
        raise ValueError("guarded forecast differs from the independent expectation")

    payloads = {"incident-inventory.json": incident_raw, "guard-expectation.json": guard_raw}
    for name in fixture.load_manifest(REPO)["fixture_profiles"]:
        scope, basename = name.split("/")
        if scope in windows:
            for suffix in ("profile", "qualification"):
                payloads[f"{name}.{suffix}"] = windows[scope][f"{basename}.{suffix}"]
    for suffix in ("profile", "qualification"):
        payloads[f"negative/guarded.{suffix}"] = windows["forecast"][f"{guard_name}.{suffix}"]

    with projector(kernel, wheels) as engine:
        from dincharya.personal_lunar import assessment
        from prototypes.panchang.guarded import GuardedCalendar

        rehearsal = json.loads((REPO / fixture.REHEARSAL).read_bytes())
        for basis in ("instant", "sunrise"):
            recorded, = (r for r in rehearsal if r["case"] == "CAL-007 held-out mapping"
                         and r["rule"]["birth_basis"] == basis and r["rule"]["convention"] == "purnimanta")
            first, end = map(date.fromisoformat, (recorded["first"], recorded["end"]))
            profile, qualification = engine.prepare(recorded["rule"], first, end, as_of=first)
            if (fixture.digest(profile), fixture.digest(qualification)) != (recorded["profile_sha256"], recorded["qualification_sha256"]):
                raise ValueError("ordinary annual profile differs from reviewed rehearsal")
            payloads[f"annual/{basis}.profile"], payloads[f"annual/{basis}.qualification"] = profile, qualification

        first, end = date(2031, 8, 1), date(2031, 10, 15)
        adhika, adhika_qualification = engine.prepare(rule(7, "amanta", month="bhadrapada", intercalation="adhika"),
                                                     first, end, as_of=first)
        recorded, = (r for r in json.loads((REPO / fixture.ADHIKA).read_bytes())
                     if r["kind"] == "future_algorithm_only" and r["rule"] == json.loads(adhika)["rule"])
        if (fixture.digest(adhika), fixture.digest(adhika_qualification)) != (recorded["profile_sha256"], recorded["receipt_sha256"]):
            raise ValueError("Adhika profile differs from reviewed rehearsal")
        payloads["annual/adhika.profile"], payloads["annual/adhika.qualification"] = adhika, adhika_qualification

        overlap = overlap_bundle(engine)
        if fixture.digest(overlap[1]) != reviewed["overlap_qualification_sha256"]:
            raise ValueError("overlapping profile differs from independent review")
        payloads["negative/overlap.profile"], payloads["negative/overlap.qualification"] = overlap

        calendar = GuardedCalendar(kernel)
        questions = (HISTORICAL, BASIS_LOOKUP.format(" at 12 PM"), BASIS_LOOKUP.format(""))
        lookup = {question: historical_answer(calendar, question) for question in questions}
        anchors = [lookup[question]["context"]["basis"]["purnimanta"] for question in questions]
        annual = {}
        for source in anchors:
            for year in (2026, 2027, 2028):
                month, basis = source["month"], source["birth_basis"]
                key = str(year) if month == "margashirsha" else f"{month}-{basis}-{year}"
                annual[key] = assessment(calendar, source | {"repeated": "review"}, year)
        historical = {"lookup": lookup, "annual": annual}
        fixture.check_historical(REPO, historical)
        payloads["historical.json"] = canonical(historical).encode("ascii")

    output.mkdir(mode=0o700)
    for name, data in payloads.items():
        path = output / name
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_bytes(data)
    (output / "index.json").write_text(canonical({"version": 1,
        "incident_inventory_sha256": fixture.digest(incident_raw),
        "files": {name: fixture.digest(data) for name, data in payloads.items()}}), encoding="ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-assets", type=Path)
    parser.add_argument("--prepare-overlap", type=Path, nargs=2, metavar=("ASSETS", "OUTPUT"))
    parser.add_argument("inputs", nargs="*", type=Path,
                        metavar="ASSETS INCIDENT FORECAST APPROVED_INCIDENT REVIEWED_GUARD OUTPUT")
    args = parser.parse_args()
    if args.verify_assets and not args.prepare_overlap and not args.inputs:
        public_assets(args.verify_assets)
        print("PASS exact public kernel and six wheel pins")
    elif args.prepare_overlap and not args.verify_assets and not args.inputs:
        prepare_overlap(*args.prepare_overlap)
    elif len(args.inputs) == 6 and not args.verify_assets and not args.prepare_overlap:
        prepare(*args.inputs)
    else:
        parser.error("supply --verify-assets or the six explicit fixture inputs")


if __name__ == "__main__":
    main()
