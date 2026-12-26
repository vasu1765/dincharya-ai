"""Build one independent Delhi inventory before running the pinned projector."""
import argparse
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from dincharya.lunar_candidate import _ENGINE_ROOT, _pins, prepare_projected
from dincharya.lunar_environment import verify_dependencies
from dincharya.lunar_persistence import canonical, digest, engine_digest
from dincharya.lunar_qualification import qualify

IST = ZoneInfo("Asia/Kolkata")
DAY = date(2027, 1, 17)
END = DAY + timedelta(days=1)
AS_OF = date(2026, 12, 2)
RULE = dict(frequency="monthly", ordinal=9, month=None, convention="purnimanta",
            intercalation="ordinary", repeated="review", birth_basis="explicit_rule")
FILES = ("EnglishRP2627.zip", "delhi-2027-01.html", "Delhi2027.pdf")
MODELS = ["upper_limb_50", "pac_47_hypothesis"]
GUARD, DIAGNOSTIC = 300, 90
MINUTE_ROUNDING = (timedelta(seconds=30), timedelta(seconds=60))


def require(predicate, message):
    if not predicate:
        raise ValueError(message)


def encoded(value):
    return canonical(value).encode("ascii")


def stamp(day, minute=0):
    return datetime.combine(day, time.min, IST) + timedelta(minutes=minute)


def sources(public):
    manifest = (_ENGINE_ROOT / "independent-reference-sources.json").read_bytes()
    expected = (_ENGINE_ROOT / "independent-calendar-references.json").read_bytes()
    accepted = json.loads((_ENGINE_ROOT / "independent-qualification-results.json").read_bytes())
    require((digest(manifest), digest(expected)) ==
            (accepted["reference_manifest_sha256"], accepted["reference_fixture_sha256"]),
            "unaccepted reference linkage")
    pins = {row["file"]: row for row in json.loads(manifest)["sources"]}
    extracted = {row["edition"]: row for row in json.loads(expected)["sources"]}
    entries = [pins[name] for name in FILES]
    observations = []
    for entry in entries:
        row = extracted[entry["edition"]]
        require(digest((public / entry["file"]).read_bytes()) == entry["sha256"] == row["sha256"],
                "publisher source digest mismatch")
        observations.append(row["extraction"])
    return manifest, observations, entries


def cycle_number(new_moon):
    """Apply the documented logical key convention to a published conjunction."""
    epoch = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
    period = timedelta(days=29.530588861)
    offset = new_moon - epoch
    cycle = round(offset / period)
    # Every possible instant in the publisher-minute band must fit the same
    # 3-day key acceptance band. The mean period is identity vocabulary only.
    require(abs(offset - cycle * period)+max(MINUTE_ROUNDING) <= timedelta(days=3),
            "published conjunction cannot bind a unique canonical cycle")
    return cycle


def published_inventory(pac, html, pdf):
    """Use publisher facts only. This certification is limited to one clear Shukla day."""
    days = [DAY + timedelta(days=offset) for offset in (-1, 0, 1)]
    html_days = {date.fromisoformat(day): (minute, ordinal) for day, minute, ordinal in html["rows"]}
    pdf_days = {date.fromisoformat(day): (minute, ordinal) for day, minute, ordinal in pdf["rows"]}
    require(all(day in html_days and day in pdf_days and html_days[day] == pdf_days[day] for day in days),
            "local sunrise grids differ or are incomplete")
    pac_days = {date.fromisoformat(row[0]): row for row in pac["rows"]}
    require(all(day in pac_days for day in days), "missing PAC days")
    local = [stamp(day, html_days[day][0]) for day in days]
    edges = sorted((stamp(day, minute), ordinal)
                   for day, row in pac_days.items() for ordinal, minute in row[5])
    # Include one earlier and one later PAC transition around the full window.
    # Consecutive ordinal steps certify that an unobserved/short Tithi has not
    # silently disappeared from the source span. Then require one target span.
    earlier = [i for i, (at, _) in enumerate(edges) if at < stamp(DAY)]
    later = [i for i, (at, _) in enumerate(edges) if at > stamp(END)]
    require(bool(earlier and later), "unbracketed civil window")
    # Include an edge before the previous sunrise and after the next sunrise.
    before = [i for i, (at, _) in enumerate(edges) if at < local[0]]
    after = [i for i, (at, _) in enumerate(edges) if at > local[-1]]
    require(bool(before and after), "unbracketed adjacent sunrises")
    span = edges[min(earlier[-1], before[-1]):max(later[0], after[0])+1]
    require(all(a < b and j == i % 30 + 1 for (a,i),(b,j) in zip(span, span[1:])),
            "missing, duplicate or conflicting PAC transition")
    civil_open, civil_close = stamp(DAY), stamp(END)
    targets = [(a,b) for (a,i),(b,_) in zip(span, span[1:]) if i == RULE["ordinal"]
               and a-MINUTE_ROUNDING[0] < civil_close and b+MINUTE_ROUNDING[1] > civil_open]
    require(len(targets) == 1, "target interval inventory is incomplete or ambiguous")
    start, end = targets[0]
    require([html_days[day][1] for day in days] == [8,9,10],
            "independent grid does not show a single target sunrise")
    require(pac_days[DAY][2] == RULE["ordinal"], "PAC Paksha/Tithi differs")
    # Ensure no other sunrise or civil boundary is close enough to make the
    # clear single-sunrise disposition ambiguous under publication rounding.
    rounding_budget = sum(part.total_seconds() for part in MINUTE_ROUNDING)
    published_margin = min((right-left).total_seconds() for left,right in (
        (local[0], start), (start, local[1]), (local[1], end), (end, local[2]),
        (start, civil_open), (civil_open, end), (end, civil_close))) - rounding_budget
    require(published_margin > GUARD, "published bounds touch the sunrise or civil guard")
    # Shukla uses the same named month in both conventions. The PAC label and
    # ordinary classification are direct; the Delhi PDF heading corroborates
    # the month. This mapping is deliberately unclaimed for Krishna/Adhika.
    month, kind = pac_days[DAY][3:5]
    require(kind == "ordinary" and month in pdf["displayed_purnimanta_months"][DAY.month-1],
            "ordinary month not corroborated")
    new_moons = [at for at, n in edges if n == 1]
    previous = [at for at in new_moons if at < start]
    following = [at for at in new_moons if at > end]
    require(bool(previous and following), "missing enclosing conjunctions")
    opening, closing = previous[-1], following[0]
    cycle = cycle_number(opening)
    require(cycle_number(closing) == cycle+1, "nonconsecutive conjunction mapping")
    civil_days = [opening.date()+timedelta(days=i)
                  for i in range((closing.date()-opening.date()).days+1)]
    require(all(day in pac_days for day in civil_days), "missing PAC month classification days")
    month_days = [day for day in civil_days
                  if opening+MINUTE_ROUNDING[1] < stamp(day, pac_days[day][1]) < closing-MINUTE_ROUNDING[0]]
    require(DAY in month_days and all(pac_days[d][3:5] == [month, kind] for d in month_days),
            "PAC month and classification do not hold between conjunctions")
    outcome = dict(cycle=cycle, month=month, intercalation=kind, anchor=DAY.isoformat(),
                   status="selected", reason="single_sunrise", day=DAY.isoformat())
    return [outcome], dict(
        published_sunrises=[s.isoformat() for s in local],
        published_ordinals=[html_days[d][1] for d in days],
        transition_span=[[at.isoformat(), n] for at,n in span],
        target_interval=[start.isoformat(), end.isoformat()],
        conjunctions=[opening.isoformat(), closing.isoformat()],
        conservative_published_margin_seconds=published_margin)


def timing_review(kernel, metadata, wheels, evidence):
    """Corroborate publisher bounds against both actual sunrise hypotheses."""
    _pins(_ENGINE_ROOT, kernel, wheels)
    verify_dependencies(metadata["dependencies"], wheels)
    from prototypes.panchang.astronomy import Astronomy
    from prototypes.panchang.guarded import edge_window
    from prototypes.panchang.recurrence import DATE_GUARD_SECONDS
    from prototypes.panchang.reference_policy import PUBLISHER_TOLERANCE_SECONDS

    require((GUARD, DIAGNOSTIC) == (DATE_GUARD_SECONDS, PUBLISHER_TOLERANCE_SECONDS),
            "configured policy differs from engine policy")
    start, end = map(datetime.fromisoformat, evidence["target_interval"])
    published = list(map(datetime.fromisoformat, evidence["published_sunrises"]))
    with Astronomy(kernel) as astronomy:
        model = astronomy.tithi_interval(start+(end-start)/2)
        actual = [datetime.fromisoformat(model[key]) for key in ("start", "end")]
        residuals = [(a-b).total_seconds() for a,b in zip(actual, (start,end))]
        require(model["ordinal"] == RULE["ordinal"] and all(abs(x) <= DIAGNOSTIC for x in residuals),
                "PAC geocentric endpoint diagnostic failed")
        entry = edge_window(actual[0], RULE["ordinal"], [(RULE["ordinal"], start.isoformat())])
        exit_ = edge_window(actual[1], RULE["ordinal"]+1, [(RULE["ordinal"]+1, end.isoformat())])
        dawns = [[astronomy.sunrise(s.date(), name) for name in MODELS] for s in published]
        # Enclose both numerical hypotheses and the conservative published band.
        bounds = [(min(*pair, obs-MINUTE_ROUNDING[0]), max(*pair, obs+MINUTE_ROUNDING[1]))
                  for pair,obs in zip(dawns, published)]
        margin = min((right-left).total_seconds() for left,right in (
            (bounds[0][1], entry[0]), (entry[1], bounds[1][0]),
            (bounds[1][1], exit_[0]), (exit_[1], bounds[2][0]),
            (entry[1], stamp(DAY)), (stamp(DAY), exit_[0]), (exit_[1], stamp(END))))
        require(margin > GUARD, "combined sunrise/transition envelope enters guard")
        return dict(endpoint_residual_seconds=[round(value, 3) for value in residuals],
                    joint_margin_seconds=round(margin, 3),
                    model_sunrises_local=[[s.astimezone(IST).isoformat() for s in pair] for pair in dawns])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inventory", "candidate", "timing", "qualify"))
    parser.add_argument("public", type=Path)
    parser.add_argument("wheels", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate-sha256")
    parser.add_argument("--inventory-sha256")
    parser.add_argument("--timing-sha256")
    args = parser.parse_args()
    source, observations, entries = sources(args.public)
    inventory, facts = published_inventory(*observations)
    facts["sources"] = [{k: row[k] for k in ("url","sha256","file","geographic_profile")} for row in entries]
    policy = dict(engine_sha256=engine_digest(_ENGINE_ROOT), source_sha256=digest(source),
                  location="delhi", timezone="Asia/Kolkata", guard_seconds=GUARD, publisher_seconds=DIAGNOSTIC)
    scope = dict(version=1, **policy, rule=RULE, first=DAY.isoformat(), end=END.isoformat(),
                 sunrise_models=MODELS)
    coverage = encoded(dict(version=1, **policy, entries=[
        dict(rule=RULE, first=DAY.isoformat(), end=END.isoformat(), evidence="direct")]))
    independent = encoded(dict(version=1, evidence="direct",
                               scope=dict(scope, coverage_sha256=digest(coverage)), outcomes=inventory))
    args.output.mkdir(exist_ok=True)
    if args.action == "inventory":
        outputs = {"coverage.json": coverage, "inventory.json": independent, "observations.json": encoded(facts)}
    else:
        for filename, raw in (("coverage.json",coverage), ("inventory.json", independent)):
            require((args.output/filename).read_bytes() == raw, f"{filename} differs from independent derivation")
        metadata = json.loads((_ENGINE_ROOT / "ephemeris.json").read_bytes())
        kernel = args.public / metadata["filename"]
        wheels = {item["filename"]: args.wheels / item["filename"] for item in metadata["wheel_artifacts"]}
        pins = dict(coverage=coverage, coverage_digest=digest(coverage), source_manifest=source,
                    kernel=kernel, wheels=wheels, as_of=AS_OF)
        if args.action == "candidate":
            raw, _ = prepare_projected(RULE, DAY, END, **pins)
            outputs = {"candidate.json": raw}
        elif args.action == "timing":
            review = timing_review(kernel, metadata, wheels, facts)
            outputs = {"timing.json": encoded(dict(review, observations_sha256=digest(encoded(facts)),
                                                    inventory_sha256=digest(independent)))}
        else:
            timing_raw = (args.output/"timing.json").read_bytes()
            require(digest(timing_raw) == args.timing_sha256, "reviewed timing digest mismatch")
            timing = json.loads(timing_raw)
            require(timing["observations_sha256"] == digest(encoded(facts))
                    and timing["inventory_sha256"] == args.inventory_sha256
                    and timing["joint_margin_seconds"] > GUARD
                    and len(timing["endpoint_residual_seconds"]) == 2
                    and all(abs(x) <= DIAGNOSTIC for x in timing["endpoint_residual_seconds"]),
                    "timing review scope or diagnostic mismatch")
            raw = (args.output/"candidate.json").read_bytes()
            profile, receipt = qualify(raw, independent, candidate_digest=args.candidate_sha256,
                                       inventory_digest=args.inventory_sha256, **pins)
            outputs = {"profile.json": profile, "receipt.json": receipt}
    for filename, raw in outputs.items():
        with (args.output/filename).open("xb") as target:
            target.write(raw)
        print(digest(raw), filename)


if __name__ == "__main__":
    main()
