"""Invented review inputs used only by offline tests and disposable acceptance."""
from datetime import date, timedelta
import json
import sys

from dincharya.lunar_persistence import canonical, digest, engine_digest
from dincharya.lunar_qualification import qualify
from lunar_profile_fixture import ENGINE, SOURCE, artifact


def encoded(value):
    return canonical(value).encode("ascii")


def reviewed_inputs(today, ordinal=11):
    source = digest(SOURCE)
    engine = engine_digest(ENGINE)
    metadata = json.loads((ENGINE / "ephemeris.json").read_bytes())
    bundle = artifact(today)
    bundle.update(scope="research", end=(today+timedelta(days=60)).isoformat())
    bundle["rule"]["ordinal"] = ordinal
    bundle["forecasts"] = bundle["forecasts"][:2]
    reasons = ("single_sunrise", "skipped_at_sunrise")
    for row, reason in zip(bundle["forecasts"], reasons):
        row["reason"] = reason
        if ordinal > 15:
            for field in ("anchor", "day"):
                if row[field]:
                    row[field] = (date.fromisoformat(row[field])+timedelta(days=12)).isoformat()
    scope = {key: value for key, value in bundle.items() if key not in ("scope", "forecasts")}
    coverage = encoded(dict(version=1, engine_sha256=engine, source_sha256=source, location="delhi",
        timezone="Asia/Kolkata", guard_seconds=300, publisher_seconds=90,
        entries=[dict(rule=dict(bundle["rule"], ordinal=o), first=bundle["first"], end=bundle["end"],
                      evidence="direct") for o in (11, 26, 12, 13)]))
    scope["coverage_sha256"] = digest(coverage)
    inventory = dict(version=1, evidence="direct", scope=scope,
                     outcomes=[{k: v for k, v in row.items() if k != "margin_seconds"}
                               for row in bundle["forecasts"]])
    candidate = dict(version=1, authority="none", qualification="unqualified-research", evidence="direct",
                     coverage_sha256=digest(coverage), profile_sha256=digest(encoded(bundle)),
                     engine_sha256=engine, source_sha256=source, kernel_sha256=metadata["sha256"],
                     dependency_sha256={w["filename"]: w["sha256"] for w in metadata["wheel_artifacts"]},
                     profile=bundle)
    return candidate, inventory, coverage


def prepare(today, ordinal):
    candidate, inventory, coverage = reviewed_inputs(today, ordinal)
    a, b = encoded(candidate), encoded(inventory)
    return qualify(a,b,candidate_digest=digest(a),inventory_digest=digest(b),coverage=coverage,
                   coverage_digest=digest(coverage),source_manifest=SOURCE,as_of=today)


if __name__ == "__main__":
    today = date.fromisoformat(sys.argv[1])
    for label, ordinal in (("left",11),("right",26),("timeout",12),("missing",13)):
        profile, qualification = prepare(today, ordinal)
        for field, raw in (("profile",profile),("qualification",qualification)):
            literal = raw.decode("ascii").replace("'", "''")
            print(f"SELECT set_config('lun.{label}_{field}', '{literal}', false);")
            print(f"SELECT set_config('lun.{label}_{field}_sha', '{digest(raw)}', false);")
