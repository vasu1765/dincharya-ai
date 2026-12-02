"""Invented review inputs used only by offline tests and disposable acceptance."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import date, timedelta
import json
import sys
from types import SimpleNamespace
from unittest.mock import patch

from dincharya.lunar_persistence import _date, canonical, digest, engine_digest
from dincharya.lunar_qualification import qualify
from lunar_profile_fixture import ENGINE, SOURCE, artifact


def encoded(value):
    return canonical(value).encode("ascii")


def reviewed_inputs(today, ordinal=11, source_manifest=SOURCE):
    source = digest(source_manifest)
    engine = engine_digest(ENGINE)
    metadata = json.loads((ENGINE / "ephemeris.json").read_bytes())
    bundle = artifact(today)
    bundle.update(scope="research", end=(today+timedelta(days=60)).isoformat())
    bundle["rule"]["ordinal"] = ordinal
    bundle["source_sha256"] = source
    selected, withheld = bundle["forecasts"][:2]
    second = deepcopy(selected)
    second["cycle"] = 3
    second["margin_seconds"] = 500
    for field in ("anchor", "day"):
        second[field] = (date.fromisoformat(second[field])+timedelta(days=14)).isoformat()
    bundle["forecasts"] = [selected, second, withheld]
    reasons = ("single_sunrise", "single_sunrise", "skipped_at_sunrise")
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
                      evidence="direct") for o in (11, 26, 12, 13, 10)]))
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


@contextmanager
def fixture_reproduction(candidate):
    """Invented projector/environment pins for tests, never scientific evidence."""
    expected = deepcopy(candidate)
    metadata = json.loads((ENGINE / "ephemeris.json").read_bytes())
    dependencies = {w["filename"]: w["sha256"] for w in metadata["wheel_artifacts"]}

    def project(rule, first, end, kernel):
        profile = expected["profile"]
        if rule != profile["rule"] or (first, end) != (_date(profile["first"]), _date(profile["end"])):
            raise ValueError("fixture reproduction scope mismatch")
        for row in profile["forecasts"]:
            identity = dict(version=2, convention=rule["convention"], month=row["month"],
                            intercalation=row["intercalation"], lunation_cycle=row["cycle"],
                            paksha="shukla" if rule["ordinal"] <= 15 else "krishna",
                            tithi=(rule["ordinal"]-1)%15+1)
            yield SimpleNamespace(calendar_key=canonical(identity), anchor=_date(row["anchor"]),
                                  date=_date(row["day"]) if row["day"] else None, reason=row["reason"],
                                  minimum_margin_seconds=row["margin_seconds"])

    with patch("dincharya.lunar_qualification._pins", return_value=(metadata["sha256"], dependencies)), \
         patch("dincharya.lunar_qualification.verify_dependencies"), \
         patch("dincharya.lunar_qualification._project", side_effect=project):
        yield dict(kernel="invented fixture kernel", wheels={})


def prepare(today, ordinal, source_manifest=SOURCE):
    candidate, inventory, coverage = reviewed_inputs(today, ordinal, source_manifest)
    a, b = encoded(candidate), encoded(inventory)
    with fixture_reproduction(candidate) as pins:
        return qualify(a,b,candidate_digest=digest(a),inventory_digest=digest(b),coverage=coverage,
                       coverage_digest=digest(coverage),source_manifest=source_manifest,as_of=today,**pins)


def sql_setting(label, raw):
    literal = raw.decode("ascii").replace("'", "''")
    print(f"SELECT set_config('lun.{label}', '{literal}', false);")
    print(f"SELECT set_config('lun.{label}_sha', '{digest(raw)}', false);")


if __name__ == "__main__":
    today = date.fromisoformat(sys.argv[1])
    for label, ordinal in (("left", 11), ("right", 26), ("timeout", 12), ("missing", 13), ("race", 10)):
        profile, qualification = prepare(today, ordinal)
        sql_setting(label+"_profile", profile)
        sql_setting(label+"_qualification", qualification)
    profile, qualification = prepare(today, 26, SOURCE+b" Incompatible reviewed provenance.")
    sql_setting("incompatible_profile", profile)
    sql_setting("incompatible_qualification", qualification)
    synthetic = artifact(today)
    synthetic["rule"]["ordinal"] = 26
    sql_setting("synthetic_partner", encoded(synthetic))
    sql_setting("synthetic_source", SOURCE)
