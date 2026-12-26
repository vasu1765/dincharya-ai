"""Scoped 2027 evidence batch. Run each phase in its own offline process."""
import argparse
from bisect import bisect_right
from collections import Counter
from datetime import date, datetime, timedelta
import json
from pathlib import Path

from cal004b_inventory import AS_OF, IST, MODELS, encoded
from cal005a_inventory import (DIAGNOSTIC, GUARD, ONE_DAY, _ENGINE_ROOT, disposition, edge_band,
                              evidence, inventory_for, require, rule, stamp)
from dincharya.lunar_offline_batch import verified_batch
from dincharya.lunar_persistence import digest, engine_digest

FIRST, END = date(2027,1,1), date(2027,3,8)


def write(path, value):
    with path.open("xb") as target:
        target.write(encoded(value))


def pair_compatible(left, right):
    """The shared coverage pin and exact bounds must agree as in runtime."""
    if not all(row["receipt_sha256"] for row in (left, right)):
        return False
    left_rule, right_rule = left["rule"], right["rule"]
    return (left_rule["ordinal"] <= 15
            and right_rule == dict(left_rule, ordinal=left_rule["ordinal"]+15)
            and all(left[key] == right[key] for key in ("first", "end", "coverage_sha256"))
            and bool(left["selected_days"] and right["selected_days"])
            and not set(left["selected_days"]) & set(right["selected_days"]))


def build_inputs(public, first=FIRST, end=END, publications=evidence):
    source, pins, publisher = publications(public)
    independent = publisher.derive_window(first, end)
    snapshots = publisher.check_month_snapshots(first, end)
    policy = dict(engine_sha256=engine_digest(_ENGINE_ROOT), source_sha256=digest(source),
                  location="delhi", timezone="Asia/Kolkata", guard_seconds=GUARD,
                  publisher_seconds=DIAGNOSTIC)
    rows_by_rule = {n: inventory_for(rule(n), independent) for n in independent}
    entries = [dict(rule=rule(n), first=first.isoformat(), end=end.isoformat(),
                    evidence="partial" if blockers else "direct")
               for n, (_,blockers) in rows_by_rule.items()]
    coverage = dict(version=1, **policy, entries=entries)
    inventories = {}
    for n, entry in enumerate(entries, 1):
        scope = {k:v for k,v in entry.items() if k != "evidence"}
        outcomes, blockers = rows_by_rule[n]
        inventories[str(n)] = dict(blockers=blockers, inventory=dict(
            version=1, evidence=entry["evidence"], outcomes=outcomes,
            scope=dict(version=1, **policy, **scope, sunrise_models=MODELS,
                       coverage_sha256=digest(encoded(coverage)))))
    input_data = dict(horizon=publisher.horizon(), checked_month_snapshots=snapshots,
                     source_artifacts=[{k:p[k] for k in ("file","url","sha256")} for p in pins],
                     rules=inventories)
    return source, coverage, independent, input_data


class Timing:
    def __init__(self, astronomy, first=FIRST, end=END):
        self.astronomy = astronomy
        roots = astronomy._transitions(stamp(first-3*ONE_DAY), stamp(end+3*ONE_DAY))
        self.edges = {n:[] for n in range(1,31)}
        for root in roots:
            self.edges[root["ordinal"]].append(datetime.fromisoformat(root["at"]))

    def endpoint(self, published, ordinal):
        matches = [at for at in self.edges[ordinal] if abs(at-published) < ONE_DAY]
        require(len(matches) == 1, "missing or ambiguous calculated endpoint")
        actual = matches[0]
        residual = (actual-published).total_seconds()
        require(abs(residual) <= DIAGNOSTIC, "PAC endpoint exceeds 90-second diagnostic")
        a,b = edge_band(published)
        return (min(a, actual-timedelta(seconds=0.05)), max(b, actual)), residual

    def check(self, occurrence):
        row = occurrence.row
        start, a = self.endpoint(occurrence.start, occurrence.ordinal)
        end, b = self.endpoint(occurrence.end, occurrence.ordinal%30+1)
        dawns = []
        for day, published, _ in occurrence.dawns:
            low, high = edge_band(published)
            pair = [self.astronomy.sunrise(day, model) for model in MODELS]
            dawns.append((day, (min(low,*pair), max(high,*pair))))
        observed_status, matches, reason = disposition(start, end, dawns)
        anchor = matches[0] if matches else occurrence.start.date()
        require(matches or start[0].astimezone(IST).date() == start[1].astimezone(IST).date(),
                "combined timing bounds straddle a withheld civil anchor")
        require((observed_status, reason, anchor.isoformat()) ==
                (row["status"], row["reason"], row["anchor"]),
                "combined timing bounds change independent disposition or anchor")
        return max(abs(a),abs(b))


def run(phase, public, wheels, root, *, first=FIRST, end=END, publications=evidence):
    source, coverage, intervals, inputs = build_inputs(public, first, end, publications)
    if phase == "inventory":
        root.mkdir(exist_ok=True)
        write(root/"coverage.json", coverage)
        write(root/"independent.json", inputs)
        print("PAC/Delhi horizon", inputs["horizon"])
        return
    for name,value in (("coverage.json",coverage),("independent.json",inputs)):
        require((root/name).read_bytes() == encoded(value), "independent inputs changed after derivation")
    meta=json.loads((_ENGINE_ROOT/"ephemeris.json").read_bytes())
    wires = encoded(coverage)
    pins=dict(kernel=public/meta["filename"], wheels={w["filename"]:wheels/w["filename"]
                for w in meta["wheel_artifacts"]}, coverage=wires, coverage_digest=digest(wires),
              source_manifest=source, as_of=AS_OF)
    if phase == "candidate":
        (root/"candidates").mkdir()
    else:
        (root/"offline").mkdir()
    results = []
    with verified_batch(**pins) as (astronomy, prepare, qualify):
        from prototypes.panchang.astronomy import Unsupported

        if phase == "candidate":
            for ordinal in intervals:
                try:
                    candidate, _ = prepare(rule(ordinal), first, end)
                except (ValueError, Unsupported) as exc:
                    write(root/"candidates"/f"{ordinal}.error.json", str(exc))
                else:
                    (root/"candidates"/f"{ordinal}.json").write_bytes(candidate)
            return
        timing = Timing(astronomy, first, end)
        for ordinal, occurrences in intervals.items():
            item = inputs["rules"][str(ordinal)]
            inventory = item["inventory"]
            inventory_bytes = encoded(inventory)
            blockers = list(item["blockers"])
            selected = [r["day"] for r in inventory["outcomes"] if r["day"]]
            counts = dict(Counter(r["status"] for r in inventory["outcomes"]))
            residual = None
            candidate_path = root/"candidates"/f"{ordinal}.json"
            candidate = candidate_path.read_bytes() if candidate_path.is_file() else None
            sha = digest(candidate) if candidate is not None else None
            receipt_sha = profile_sha = None
            if candidate is None:
                blockers.append(json.loads((root/"candidates"/f"{ordinal}.error.json").read_bytes()))
            if not blockers:
                try:
                    residual = round(max(timing.check(o) for o in occurrences),3)
                    profile, receipt = qualify(candidate, inventory_bytes, candidate_digest=sha,
                                               inventory_digest=digest(inventory_bytes))
                except (ValueError, Unsupported) as exc:
                    blockers.append(str(exc))
                else:
                    receipt_sha, profile_sha = digest(receipt),digest(profile)
                    (root/"offline"/f"{ordinal}.receipt.json").write_bytes(receipt)
                    (root/"offline"/f"{ordinal}.profile.json").write_bytes(profile)
            results.append(dict(rule=rule(ordinal), first=first.isoformat(), end=end.isoformat(),
                evidence="direct" if receipt_sha else "partial", independent_inventory_evidence=inventory["evidence"],
                selected_days=selected, outcomes=counts, rejection_reasons=blockers,
                max_endpoint_residual_seconds=residual, coverage_sha256=digest(wires),
                inventory_sha256=digest(inventory_bytes), candidate_sha256=sha,
                receipt_sha256=receipt_sha, profile_sha256=profile_sha))
    pairs = [[n,n+15] for n in range(1,16) if pair_compatible(results[n-1],results[n+14])]
    matrix = dict(version=1, source_horizon=inputs["horizon"], first=first.isoformat(),
                  end=end.isoformat(), independent_input_sha256=digest(encoded(inputs)),
                  coverage_sha256=digest(wires), compatible_pairs=pairs,
                  kernel_sha256=meta["sha256"], wheel_sha256={w["filename"]:w["sha256"] for w in meta["wheel_artifacts"]},
                  rules=results)
    write(root/"matrix.json", matrix)
    print("Offline receipts", sum(bool(r["receipt_sha256"]) for r in results), "compatible pairs", pairs)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("inventory","candidate","qualify"))
    parser.add_argument("public", type=Path)
    parser.add_argument("wheels", type=Path)
    parser.add_argument("output", type=Path)
    args=parser.parse_args()
    run(args.phase, args.public, args.wheels, args.output)

if __name__ == "__main__":
    main()
