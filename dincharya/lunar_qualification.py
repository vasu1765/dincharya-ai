"""Prepare exact reviewed publication inputs offline. Database roles authorize publication."""
from datetime import date
import json
import math

from dincharya.lunar_candidate import _ENGINE_ROOT, _coverage, _forecasts, _pins, _project, _window
from dincharya.lunar_environment import verify_dependencies
from dincharya.lunar_persistence import _date, _object, canonical, digest, engine_digest, validate_bundle

MAX_REVIEW_BYTES = 131072


def _checked_json(raw, expected, label):
    if type(raw) is not bytes or len(raw) > MAX_REVIEW_BYTES or digest(raw) != expected:
        raise ValueError(f"{label} digest or size mismatch")
    value = json.loads(raw)
    if canonical(value).encode("ascii") != raw:
        raise ValueError(f"{label} encoding is not canonical")
    return value


def qualify(candidate_raw, inventory_raw, *, candidate_digest, inventory_digest,
            coverage, coverage_digest, source_manifest, kernel, wheels, as_of, engine_root=_ENGINE_ROOT):
    """Reproject and cross-check a candidate against a reviewed inventory.

    The reviewer independently pins all inputs. Exact kernel, wheel and installed
    dependency checks precede a complete ordered reprojection, including withheld
    entries. Matching candidate and inventory bytes alone are insufficient. No
    database calls occur.
    """
    return _qualify(candidate_raw, inventory_raw, candidate_digest=candidate_digest,
                    inventory_digest=inventory_digest, coverage=coverage, coverage_digest=coverage_digest,
                    source_manifest=source_manifest, kernel=kernel, wheels=wheels, as_of=as_of,
                    engine_root=engine_root)


def _qualify(candidate_raw, inventory_raw, *, candidate_digest, inventory_digest, coverage,
             coverage_digest, source_manifest, kernel, wheels, as_of, engine_root=_ENGINE_ROOT, _batch=None):
    candidate = _checked_json(candidate_raw, candidate_digest, "candidate")
    inventory = _checked_json(inventory_raw, inventory_digest, "inventory")
    _object(candidate, "version authority qualification evidence coverage_sha256 profile_sha256 "
                       "engine_sha256 source_sha256 kernel_sha256 dependency_sha256 profile")
    _object(inventory, "version evidence scope outcomes")
    research = candidate["profile"]
    _object(research, "version scope engine_sha256 source_sha256 location timezone guard_seconds publisher_seconds "
                      "sunrise_models first end rule forecasts")
    if (candidate["version"], candidate["authority"], candidate["qualification"], candidate["evidence"]) != (
            1, "none", "unqualified-research", "direct") or (
            type(inventory["version"]) is not int or inventory["version"] != 1 or inventory["evidence"] != "direct"):
        raise ValueError("independent direct evidence required")
    if research["scope"] != "research" or candidate["profile_sha256"] != digest(canonical(research).encode("ascii")):
        raise ValueError("candidate profile digest or scope mismatch")

    engine, source = engine_digest(engine_root), digest(source_manifest)
    metadata = json.loads((engine_root / "ephemeris.json").read_bytes())
    kernel_sha, dependencies = (_pins(engine_root, kernel, wheels) if _batch is None else _batch.pins)
    if ((candidate["engine_sha256"], candidate["source_sha256"], candidate["coverage_sha256"],
         candidate["kernel_sha256"], candidate["dependency_sha256"])
            != (engine, source, coverage_digest, kernel_sha, dependencies)):
        raise ValueError("candidate provenance mismatch")
    first, end = _date(research["first"]), _date(research["end"])
    _window(first, end)
    if type(as_of) is not date or end <= as_of:
        raise ValueError("expired qualification window")
    scope = {key: value for key, value in research.items() if key not in ("scope", "forecasts")}
    scope["coverage_sha256"] = coverage_digest
    if canonical(inventory["scope"]) != canonical(scope):
        raise ValueError("inventory scope differs from candidate")
    entries = _coverage(coverage, coverage_digest, engine, source)
    if entries.get((canonical(research["rule"]), research["first"], research["end"])) != "direct":
        raise ValueError("exact direct rule/window evidence required")

    forecasts = research["forecasts"]
    if type(forecasts) is not list or not 1 <= len(forecasts) <= 64:
        raise ValueError("invalid forecast inventory")
    rows, outcomes = [], []
    for forecast in forecasts:
        _object(forecast, "cycle month intercalation anchor status reason day margin_seconds")
        row = {key: value for key, value in forecast.items() if key != "reason"}
        margin = row["margin_seconds"]
        if margin is not None:
            if type(margin) not in (float, int) or not math.isfinite(margin) or not 301 <= margin <= 172800:
                raise ValueError("insufficient conservative whole-second sunrise margin")
            row["margin_seconds"] = math.floor(margin)
        outcomes.append({key: value for key, value in forecast.items() if key != "margin_seconds"})
        rows.append(row)
    if canonical(inventory["outcomes"]) != canonical(outcomes):
        raise ValueError("independent inventory differs from complete candidate outcomes")
    if not any(row["day"] and _date(row["day"]) >= as_of for row in rows):
        raise ValueError("no remaining usable forecast coverage")

    # Reuse the strict runtime row and identity shape validation. Only the
    # internal validation view carries synthetic scope.
    view = dict(research, scope="synthetic", forecasts=rows)
    raw = canonical(view).encode("ascii")
    validate_bundle(raw, expected_digest=digest(raw), engine_root=engine_root, source_manifest=source_manifest)

    # Dependency verification must precede the first astronomy import. Compare
    # the complete ordered projector output, not merely the two review inputs.
    rule = research["rule"]
    if _batch is None:
        verify_dependencies(metadata["dependencies"], wheels)
        projected = _project(rule, first, end, kernel)
    else:
        projected = _batch.project(rule, first, end)
    reproduced = _forecasts(projected, rule, first, end)
    if canonical(reproduced) != canonical(forecasts):
        raise ValueError("candidate is not the complete verified ordered reprojection")

    profile = dict(view, scope="qualified", provenance={
        "coverage_sha256": coverage_digest, "kernel_sha256": kernel_sha, "dependency_sha256": dependencies,
    })
    profile_raw = canonical(profile).encode("ascii")
    if len(profile_raw) > 65536:
        raise ValueError("qualified profile exceeds storage bound")
    qualification = dict(version=1, evidence="direct", candidate_sha256=candidate_digest,
                         inventory_sha256=inventory_digest, profile_sha256=digest(profile_raw),
                         engine_sha256=engine, source_sha256=source)
    return profile_raw, canonical(qualification).encode("ascii")
