"""Reproduce a bounded Delhi research rehearsal with accepted OC-001 inputs."""
import argparse
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from dincharya.lunar_candidate import _ENGINE_ROOT, _forecasts, _project, prepare_pair, prepare_projected
from dincharya.lunar_persistence import canonical, digest, engine_digest
from dincharya.lunar_qualification import qualify

JAN = (date(2027, 1, 8), date(2027, 2, 7))
QUARTER = (date(2027, 1, 1), date(2027, 4, 1))
SPRING = (date(2027, 4, 1), date(2027, 5, 1))
AS_OF = date(2026, 12, 2)
MONTHS = ("chaitra vaishakha jyeshtha ashadha shravana bhadrapada ashvina kartika "
          "margashirsha pausha magha phalguna").split()
CHECK = TestCase()


def encoded(item):
    return canonical(item).encode("ascii")


def rule(ordinal):
    return dict(frequency="monthly", ordinal=ordinal, month=None, convention="purnimanta",
                intercalation="ordinary", repeated="review", birth_basis="explicit_rule")


def evidence(public):
    source = (_ENGINE_ROOT / "independent-reference-sources.json").read_bytes()
    references = (_ENGINE_ROOT / "independent-calendar-references.json").read_bytes()
    results = (_ENGINE_ROOT / "independent-qualification-results.json").read_bytes()
    accepted = json.loads(results)
    CHECK.assertEqual((digest(source), digest(references)),
                      (accepted["reference_manifest_sha256"], accepted["reference_fixture_sha256"]))
    manifest, fixture = json.loads(source)["sources"], json.loads(references)["sources"]
    CHECK.assertEqual(len(manifest), len(fixture))
    for entry, extracted in zip(manifest, fixture, strict=True):
        CHECK.assertEqual(entry["sha256"], extracted["sha256"], entry["edition"])
        CHECK.assertEqual(digest((public / entry["file"]).read_bytes()), entry["sha256"], entry["edition"])
    pdf = fixture[-1]["extraction"]
    days = {date.fromisoformat(day): ordinal for day, _, ordinal in pdf["rows"]}
    CHECK.assertEqual(list(days), [date(2027, 1, 1)+timedelta(days=i) for i in range(365)])
    for entry in fixture:
        if entry["edition"].startswith("New Delhi month grid 2027-"):
            CHECK.assertTrue(all(days[date.fromisoformat(d)] == o for d, _, o in entry["extraction"]["rows"]))
    return source, days, dict(manifest_sha256=digest(source), reference_sha256=digest(references),
                             accepted_results_sha256=digest(results), verified_sources=len(manifest))


def matrix(scope, coverage_entries):
    return dict(
        version=1, scope=scope,
        axes=dict(ordinals=list(range(1,31)), paksha={"shukla":[1,15], "krishna":[16,30]},
                  months=MONTHS, conventions=["amanta","purnimanta"],
                  intercalation=["ordinary","adhika","both"], frequency=["monthly","annual"],
                  repeat_policy=["review","first","last"], birth_basis=["explicit_rule","instant","sunrise"],
                  outcomes=["selected","skipped","repeated","repeated_selected","guarded","unsupported"]),
        direct_observations=[
            dict(years=[2026,2027], convention="purnimanta", ordinals=list(range(1,31)),
                 observation="Delhi daily sunrise ordinal; 3 guarded calculated comparisons across both years"),
            dict(years=[2026,2027], observation="Delhi published monthly Purnimanta headings and 32 selected-day convention comparisons"),
            dict(editions=[1947,1948], observation="PAC Central Station daily labels; 29 Adhika observations in 1948, distinct geography"),
        ],
        partial=[
            dict(frequency="monthly", years=[2026,2027], ordinals="all", months="all ordinary names",
                 conventions="both", limitation="calculation sweep and daily ordinal checks; incomplete exact independent inventories"),
            dict(frequency="annual", years=[2026,2027], ordinals=[1], months="all ordinary names plus 2026 Adhika Jyeshtha",
                 conventions="both", limitation="selected dates checked; no-date outcomes incomplete"),
            dict(outcomes=["skipped","repeated","guarded"], limitation="labels or gaps corroborate cases; no complete independent identity, anchor and uncertainty inventory"),
        ],
        unsupported=[
            "all unlisted exact rule/window claims, including annual ordinals 2–30",
            "full Amanta month identity after the January–March 2027 overlap",
            "complete Adhika and both-month policy inventories, Kshaya and unsupported naming",
            "unreviewed repeat selection, event-instant admission and festival rules",
            "scheduling qualification outside explicitly reviewed windows",
        ],
        direct_exact_rule_windows=[], partial_exact_rehearsal_windows=coverage_entries,
        default_exact_rule_window_status="unsupported")


def compare(days, ordinal, first, end, forecasts):
    # Independent civil observations identify date hits and ordinal jumps. A
    # jump locates a skip between sunrises, not the projector's civil anchor.
    hits = [d for d, n in days.items() if first <= d < end and n == ordinal]
    jumps = []
    for day, before in days.items():
        after_day = day+timedelta(days=1)
        if not first <= day < end or after_day not in days:
            continue
        after = days[after_day]
        if 0 < (ordinal-before)%30 < (after-before)%30:
            jumps.append([day.isoformat(), after_day.isoformat()])
    comparisons = []
    explained = set()
    matched_jumps = []
    for row in forecasts:
        anchor = date.fromisoformat(row["anchor"])
        state = row["status"]
        if state == "selected":
            CHECK.assertIn(anchor, hits)
            explained.add(anchor)
            comparison = "published sunrise ordinal agrees"
        elif state == "repeated":
            CHECK.assertEqual((days[anchor], days[anchor+timedelta(days=1)]), (ordinal, ordinal))
            explained.update((anchor, anchor+timedelta(days=1)))
            comparison = "two consecutive published sunrises agree"
        elif state == "skipped":
            gap, = [gap for gap in jumps if row["anchor"] in gap]
            matched_jumps.append(gap)
            comparison = "published ordinal jump brackets skip; exact transition anchor unverified"
        elif state == "guarded":
            # A guarded occurrence can cover a whole adjacent publisher
            # run. Retain those observations without selecting any date.
            group = []
            day = anchor
            while day in hits:
                group.append(day)
                day += timedelta(days=1)
            explained.update(group)
            comparison = "pinned guard withheld candidate; adjacent publisher labels are observations only"
        else:
            comparison = "no independent disposition evidence"
        comparisons.append(dict(forecast=row, evidence=comparison, published_ordinal=days.get(anchor)))
    CHECK.assertEqual(sorted(explained), hits)
    CHECK.assertEqual(sorted(matched_jumps), jumps)
    return dict(published_hits=[d.isoformat() for d in hits], published_jumps=jumps, rows=comparisons)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_dir", type=Path)
    parser.add_argument("wheel_dir", type=Path)
    parser.add_argument("output", type=Path, help="new output directory")
    args = parser.parse_args()
    source, days, source_pins = evidence(args.public_dir)
    metadata = json.loads((_ENGINE_ROOT / "ephemeris.json").read_bytes())
    wheels = {item["filename"]: args.wheel_dir / item["filename"] for item in metadata["wheel_artifacts"]}
    scope = dict(engine_sha256=engine_digest(_ENGINE_ROOT), source_sha256=digest(source),
                 location="delhi", timezone="Asia/Kolkata", guard_seconds=300, publisher_seconds=90)
    cases = ((9, JAN), (24, JAN), (3, QUARTER), (12, QUARTER), (20, SPRING))
    entries = [dict(rule=rule(n), first=a.isoformat(), end=b.isoformat(), evidence="partial")
               for n, (a,b) in cases]
    coverage = encoded(dict(version=1, entries=entries, **scope))
    pins = dict(coverage=coverage, coverage_digest=digest(coverage), source_manifest=source,
                kernel=args.public_dir / metadata["filename"], wheels=wheels, as_of=AS_OF)
    # Exact miss is rejected before environment loading. The pair then verifies
    # actual installed payloads before the first astronomy import in this process.
    with CHECK.assertRaisesRegex(ValueError, "no exact evidence"):
        prepare_projected(rule(10), *JAN, **pins)
    pair = prepare_pair(rule(9), rule(24), *JAN, **pins)
    artifacts = {}
    audits = []
    for index, (ordinal, (first,end)) in enumerate(cases):
        r = rule(ordinal)
        if index < 2:
            raw, sha = pair[index]
        else:
            # The isolated process has already verified the payload and imported
            # astronomy. Start a fresh verifier for each standalone preparation.
            raw, sha = prepare_exception(args, ordinal, first, end, coverage)
        candidate = json.loads(raw)
        profile = candidate["profile"]
        forecasts = profile["forecasts"]
        reproduced = _forecasts(_project(r, first, end, pins["kernel"]), r, first, end)
        CHECK.assertEqual(encoded(reproduced), encoded(forecasts))
        CHECK.assertEqual(candidate["evidence"], "partial")
        scope_inventory = {k:v for k,v in profile.items() if k not in ("scope","forecasts")}
        inventory = encoded(dict(version=1, evidence="partial", scope=scope_inventory, outcomes=[]))
        with CHECK.assertRaisesRegex(ValueError, "independent direct evidence required"):
            qualify(raw, inventory, candidate_digest=sha, inventory_digest=digest(inventory), **pins)
        artifacts[f"candidate-{ordinal}.json"] = raw
        audits.append(dict(ordinal=ordinal, first=first.isoformat(), end=end.isoformat(),
                           candidate_sha256=sha, counts=dict(Counter(f["status"] for f in forecasts)),
                           comparison=compare(days, ordinal, first, end, forecasts)))
    obs = {f for audit in audits for f in audit["counts"]}
    CHECK.assertTrue({"selected", "repeated", "skipped", "guarded"} <= obs)
    args.output.mkdir()
    artifacts.update({"coverage.json":coverage,
                      "evidence-matrix.json":encoded(matrix(scope, entries)),
                      "results.json":encoded(dict(version=1, as_of=AS_OF.isoformat(), **scope, **source_pins,
                          kernel_sha256=metadata["sha256"],
                          wheel_sha256={x["filename"]:x["sha256"] for x in metadata["wheel_artifacts"]},
                          coverage_sha256=digest(coverage), direct_qualification_receipts=0,
                          rejected=["unlisted exact rule/window","partial independent inventory"], cases=audits))})
    for name, raw in artifacts.items():
        (args.output/name).write_bytes(raw)
        print(digest(raw), name)


def prepare_exception(args, ordinal, first, end, coverage):
    from subprocess import run
    import sys

    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"coverage.json"
        path.write_bytes(coverage)
        child = """
import sys
from datetime import date
from pathlib import Path
import json
from cal004a_rehearsal import rule, AS_OF
from dincharya.lunar_candidate import _ENGINE_ROOT, prepare_projected
from dincharya.lunar_persistence import digest
n, first, end, public, wheel, path = sys.argv[1:]
m = json.loads((_ENGINE_ROOT/'ephemeris.json').read_bytes())
coverage = Path(path).read_bytes()
raw, _ = prepare_projected(rule(int(n)), date.fromisoformat(first), date.fromisoformat(end),
    coverage=coverage, coverage_digest=digest(coverage),
    source_manifest=(_ENGINE_ROOT/'independent-reference-sources.json').read_bytes(),
    kernel=Path(public)/m['filename'],
    wheels={x['filename']:Path(wheel)/x['filename'] for x in m['wheel_artifacts']}, as_of=AS_OF)
sys.stdout.buffer.write(raw)
"""
        raw = run([sys.executable, "-B", "-c", child, str(ordinal), first.isoformat(), end.isoformat(),
                   str(args.public_dir), str(args.wheel_dir), str(path)], check=True,
                  capture_output=True).stdout
        return raw, digest(raw)


if __name__ == "__main__":
    main()
