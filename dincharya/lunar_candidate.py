"""Offline lunar candidate envelopes with no runtime admission authority."""
from datetime import date
import json
import math
import re
from pathlib import Path

from dincharya.lunar_persistence import _date, _object, canonical, digest, engine_digest, validate_bundle
from dincharya.lunar_intent import FIELDS
from dincharya.lunar_environment import verify_dependencies


def _pins(engine_root, kernel, wheels):
    root = Path(engine_root)
    metadata = json.loads((root / "ephemeris.json").read_text())
    if digest(Path(kernel).read_bytes()) != metadata["sha256"]:
        raise ValueError("kernel digest mismatch")
    pins = metadata["wheel_artifacts"]
    if set(wheels) != {entry["filename"] for entry in pins}:
        raise ValueError("dependency artifact set mismatch")
    for entry in pins:
        if digest(Path(wheels[entry["filename"]]).read_bytes()) != entry["sha256"]:
            raise ValueError("dependency digest mismatch")
    return metadata["sha256"], {entry["filename"]: entry["sha256"] for entry in pins}


def prepare(raw, *, expected_digest, engine_root, source_manifest, kernel, wheels, as_of):
    if type(as_of) is not date:
        raise ValueError("explicit evaluation date required")
    kernel_sha, dependencies = _pins(engine_root, kernel, wheels)
    bundle = validate_bundle(raw, expected_digest=expected_digest, engine_root=Path(engine_root),
                             source_manifest=source_manifest)
    if date.fromisoformat(bundle["end"]) <= as_of:
        raise ValueError("candidate expired")
    envelope = {"version": 1, "authority": "none", "qualification": "synthetic-only",
                "profile_sha256": expected_digest, "engine_sha256": bundle["engine_sha256"],
                "source_sha256": digest(source_manifest), "kernel_sha256": kernel_sha,
                "dependency_sha256": dependencies,
                "profile": bundle}
    data = canonical(envelope).encode("ascii")
    return data, digest(data)


_ENGINE_ROOT = Path(__file__).resolve().parents[1] / "prototypes" / "panchang"


def _rule(rule):
    _object(rule, "frequency ordinal month convention intercalation repeated birth_basis")
    if not (rule["frequency"] in ("monthly", "annual")
            and type(rule["ordinal"]) is int and 1 <= rule["ordinal"] <= 30
            and (rule["month"] is None if rule["frequency"] == "monthly"
                 else isinstance(rule["month"], str) and rule["month"] in FIELDS["month"])
            and rule["convention"] in ("amanta", "purnimanta")
            and rule["intercalation"] in ("ordinary", "adhika", "both")
            and rule["repeated"] in ("review", "first", "last")
            and rule["birth_basis"] in ("explicit_rule", "instant", "sunrise")):
        raise ValueError("unsupported lunar rule")


def _window(first, end):
    if (type(first) is not date or type(end) is not date
            or not date(1901, 1, 1) <= first < end <= date(2100, 1, 1)
            or (end-first).days > 366):
        raise ValueError("invalid finite projection window")


def _coverage(raw, expected_digest, engine_sha, source_sha):
    if type(raw) is not bytes or len(raw) > 262144 or digest(raw) != expected_digest:
        raise ValueError("coverage digest or size mismatch")
    data = json.loads(raw)
    if raw != canonical(data).encode("ascii"):
        raise ValueError("noncanonical coverage")
    _object(data, "version engine_sha256 source_sha256 location timezone guard_seconds publisher_seconds entries")
    pins = (1, engine_sha, source_sha, "delhi", "Asia/Kolkata", 300, 90)
    if canonical([data[key] for key in ("version", "engine_sha256", "source_sha256", "location",
                 "timezone", "guard_seconds", "publisher_seconds")]) != canonical(pins):
        raise ValueError("coverage pins or policy mismatch")
    if type(data["entries"]) is not list or not 1 <= len(data["entries"]) <= 512:
        raise ValueError("invalid coverage entries")
    entries = {}
    for item in data["entries"]:
        _object(item, "rule first end evidence")
        _rule(item["rule"])
        _window(_date(item["first"]), _date(item["end"]))
        key = (canonical(item["rule"]), item["first"], item["end"])
        if key in entries or item["evidence"] not in ("direct", "partial"):
            raise ValueError("duplicate or invalid evidence coverage")
        entries[key] = item["evidence"]
    return entries


def _project_with(projector, rule, first, end):
    from prototypes.panchang.recurrence import LunarRule

    ordinal = rule["ordinal"]
    typed = LunarRule("shukla" if ordinal <= 15 else "krishna", (ordinal - 1) % 15 + 1,
                      rule["intercalation"], rule["convention"], rule["month"],
                      rule["repeated"], rule["birth_basis"])
    return projector.project(typed, first, end).candidates


def _project(rule, first, end, kernel):
    from prototypes.panchang.astronomy import Astronomy
    from prototypes.panchang.projection import LunarProjector

    with Astronomy(Path(kernel)) as astronomy:
        return _project_with(LunarProjector(astronomy), rule, first, end)


def _forecasts(candidates, rule, first, end):
    rows = []
    cycles, dates = set(), set()
    for candidate in candidates:
        if len(rows) == 64:
            raise ValueError("too many projected forecasts")
        identity = json.loads(candidate.calendar_key or "null")
        _object(identity, "version convention month intercalation lunation_cycle paksha tithi")
        ordinal = rule["ordinal"]
        cycle = identity["lunation_cycle"]
        if (candidate.calendar_key != canonical(identity)
                or type(identity["version"]) is not int or identity["version"] != 2
                or identity["convention"] != rule["convention"]
                or identity["paksha"] != ("shukla" if ordinal <= 15 else "krishna")
                or type(identity["tithi"]) is not int or identity["tithi"] != (ordinal-1)%15+1
                or not isinstance(identity["month"], str) or identity["month"] not in FIELDS["month"]
                or rule["month"] not in (None, identity["month"])
                or identity["intercalation"] not in ("ordinary", "adhika")
                or rule["intercalation"] not in ("both", identity["intercalation"])
                or type(cycle) is not int or not -1300 <= cycle <= 1300 or cycle in cycles
                or type(candidate.anchor) is not date or not first <= candidate.anchor < end):
            raise ValueError("ambiguous or out-of-scope projector identity")
        cycles.add(cycle)
        day, margin, reason = candidate.date, candidate.minimum_margin_seconds, candidate.reason
        if day is not None:
            repeated_reason = reason == f'explicit_{rule["repeated"]}_of_repeated' and rule["repeated"] != "review"
            if (type(day) is not date or day != candidate.anchor or day in dates
                    or type(margin) not in (int, float) or not math.isfinite(margin)
                    or not 300 < margin <= 172800 or not (reason == "single_sunrise" or repeated_reason)):
                raise ValueError("invalid selected or boundary-sensitive forecast")
            # Preserve the projector precision. Runtime integer conversion is a separate gate.
            dates.add(day)
            status = "repeated_selected" if repeated_reason else "selected"
        else:
            if margin is not None:
                raise ValueError("withheld forecast has a margin")
            status = {"skipped_at_sunrise": "skipped", "repeated_requires_policy": "repeated",
                      "boundary_uncertainty": "guarded"}.get(reason, "unsupported")
        if not isinstance(reason, str) or not re.fullmatch(r"[a-z_]{1,80}", reason):
            raise ValueError("invalid projector reason")
        rows.append(dict(cycle=cycle, month=identity["month"], intercalation=identity["intercalation"],
                         anchor=candidate.anchor.isoformat(), status=status, reason=reason,
                         day=day.isoformat() if day else None, margin_seconds=margin))
    return sorted(rows, key=lambda row: (row["anchor"], row["cycle"]))


def _prepare_projected(rule, first, end, *, coverage, coverage_digest, source_manifest,
                       kernel, wheels, as_of, verify_environment, _batch=None):
    """Produce a research envelope for an exactly evidenced rule and window."""
    _rule(rule)
    _window(first, end)
    if type(as_of) is not date or end <= as_of:
        raise ValueError("candidate expired or invalid evaluation date")
    engine_sha = engine_digest(_ENGINE_ROOT)
    source_sha = digest(source_manifest)
    evidence = _coverage(coverage, coverage_digest, engine_sha, source_sha).get(
        (canonical(rule), first.isoformat(), end.isoformat()))
    if evidence is None:
        raise ValueError("no exact evidence for requested rule and window")
    kernel_sha, dependencies = (_pins(_ENGINE_ROOT, kernel, wheels) if _batch is None else _batch.pins)
    if verify_environment:
        metadata = json.loads((_ENGINE_ROOT / "ephemeris.json").read_text())
        verify_dependencies(metadata["dependencies"], wheels)
    projected = _project(rule, first, end, kernel) if _batch is None else _batch.project(rule, first, end)
    forecasts = _forecasts(projected, rule, first, end)
    profile = dict(version=1, scope="research", engine_sha256=engine_sha, source_sha256=source_sha,
                   location="delhi", timezone="Asia/Kolkata", guard_seconds=300, publisher_seconds=90,
                   sunrise_models=["upper_limb_50", "pac_47_hypothesis"], first=first.isoformat(),
                   end=end.isoformat(), rule=rule, forecasts=forecasts)
    envelope = dict(version=1, authority="none", qualification="unqualified-research", evidence=evidence,
                    coverage_sha256=coverage_digest, profile_sha256=digest(canonical(profile).encode("ascii")),
                    engine_sha256=engine_sha, source_sha256=source_sha, kernel_sha256=kernel_sha,
                    dependency_sha256=dependencies, profile=profile)
    data = canonical(envelope).encode("ascii")
    return data, digest(data)


def prepare_projected(rule, first, end, *, coverage, coverage_digest, source_manifest, kernel, wheels, as_of):
    return _prepare_projected(rule, first, end, coverage=coverage, coverage_digest=coverage_digest,
                              source_manifest=source_manifest, kernel=kernel, wheels=wheels,
                              as_of=as_of, verify_environment=True)


def prepare_pair(shukla, krishna, first, end, **pins):
    """Prepare complementary profiles from the same pinned evidence and window."""
    _rule(shukla)
    _rule(krishna)
    if shukla["ordinal"] > 15 or krishna != dict(shukla, ordinal=shukla["ordinal"]+15):
        raise ValueError("incompatible complementary lunar rules")
    left = prepare_projected(shukla, first, end, **pins)
    right = _prepare_projected(krishna, first, end, verify_environment=False, **pins)
    a, b = (json.loads(item[0]) for item in (left, right))
    provenance = ("engine_sha256", "source_sha256", "kernel_sha256", "dependency_sha256", "coverage_sha256")
    if any(a[key] != b[key] for key in provenance):
        raise ValueError("conflicting complementary profile provenance")
    selected = [{row["day"] for row in env["profile"]["forecasts"] if row["day"]} for env in (a, b)]
    if not all(any(_date(day) >= pins["as_of"] for day in dates) for dates in selected):
        raise ValueError("both profiles need remaining usable coverage")
    if selected[0] & selected[1]:
        raise ValueError("complementary selected dates collide")
    return left, right
