"""Pinned algorithm-scope forecasts for separate reviewer and publisher approval."""
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
import json
import math
import re

from dincharya.lunar_candidate import _ENGINE_ROOT, _forecasts, _pins, _project_with, _rule, _window
from dincharya.lunar_environment import verify_dependencies
from dincharya.lunar_persistence import _date, _object, canonical, digest, engine_digest, validate_bundle
from dincharya.lunar_qualification import _checked_json


FIELDS = ("version kind engine_sha256 kernel_sha256 dependency_sha256 evidence_sha256 location timezone "
          "geography sunrise_models guard_seconds publisher_seconds first end families")
GEOGRAPHY = [286139, 772090]
SUNRISE_MODELS = ["upper_limb_50", "pac_47_hypothesis"]


def _scope(raw, expected_sha256, evidence, pins, engine):
    scope = _checked_json(raw, expected_sha256, "algorithm scope")
    _object(scope, FIELDS)
    kernel, dependencies = pins
    expected = [1,"algorithm",engine,kernel,dependencies,"delhi","Asia/Kolkata",
                GEOGRAPHY,SUNRISE_MODELS,300,90]
    names = ("version","kind","engine_sha256","kernel_sha256","dependency_sha256","location","timezone",
             "geography","sunrise_models","guard_seconds","publisher_seconds")
    if canonical([scope[key] for key in names]) != canonical(expected):
        raise ValueError("algorithm engine, environment, geography or safety policy mismatch")
    first, end = _date(scope["first"]), _date(scope["end"])
    if not date(1901,1,1) <= first < end <= date(2100,1,1):
        raise ValueError("invalid algorithm calculation range")
    if (type(evidence) is not dict or not 1 <= len(evidence) <= 12
            or any(type(label) is not str or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}",label)
                   or type(data) is not bytes or not 1 <= len(data) <= 8_000_000 for label,data in evidence.items())
            or scope["evidence_sha256"] != {label:digest(data) for label,data in evidence.items()}):
        raise ValueError("historical qualification evidence differs from reviewed scope")
    families = scope["families"]
    if type(families) is not list or not 1 <= len(families) <= 12:
        raise ValueError("invalid algorithm families")
    admitted = set()
    for family in families:
        _object(family,"frequency convention intercalation")
        _rule(dict(family, ordinal=1, month=None if family["frequency"] == "monthly" else "chaitra",
                   repeated="review", birth_basis="explicit_rule"))
        key = (family["frequency"],family["convention"],family["intercalation"])
        if key in admitted:
            raise ValueError("duplicate algorithm family")
        admitted.add(key)
    return first,end,admitted


class _VerifiedProjection:
    def __init__(self, raw, expected_sha256, pins, engine, coverage, projector):
        self.scope = raw.decode("ascii")
        self.scope_sha = expected_sha256
        self.kernel_sha, self.dependencies = pins
        self.engine = engine
        self.first,self.end,self.families = coverage
        self.projector = projector

    def _require_family(self, rule):
        _rule(rule)
        if tuple(rule[key] for key in ("frequency","convention","intercalation")) not in self.families:
            raise ValueError("algorithm family is outside reviewed scope")

    def derive(self, instant, *, basis, convention, repeated):
        """Derive a named annual rule from a timezone-aware historical instant."""
        from prototypes.panchang.astronomy import DELHI

        if not isinstance(instant, datetime) or instant.utcoffset() is None:
            raise ValueError("explicit historical instant required")
        civil = instant.astimezone(DELHI).date()
        if not self.first <= civil < self.end:
            raise ValueError("event outside reviewed calculation range")
        event = self.projector.from_birth(instant,basis=basis,convention=convention,repeated=repeated)
        rule = dict(frequency="annual",ordinal=event.ordinal,month=event.month,convention=event.convention,
                    intercalation=event.intercalation,repeated=event.repeated,birth_basis=event.birth_basis)
        self._require_family(rule)
        return rule

    def forecast(self, rule, first, end):
        """Return bounded dispositions, including windows with no usable date."""
        self._require_family(rule)
        _window(first,end)
        if not self.first <= first < end <= self.end:
            raise ValueError("outside reviewed algorithm range")
        return _forecasts(_project_with(self.projector,rule,first,end),rule,first,end)

    def prepare(self, rule, first, end, *, as_of):
        """Produce exact inputs for human-reviewed authorization. This cannot publish."""
        forecast = self.forecast(rule,first,end)
        if type(as_of) is not date or end <= as_of:
            raise ValueError("expired algorithm window")
        rows = []
        for projection in forecast:
            row = {key:value for key,value in projection.items() if key != "reason"}
            margin = row["margin_seconds"]
            if margin is not None:
                if math.floor(margin) <= 300:
                    row.update(status="guarded",day=None,margin_seconds=None)
                else:
                    row["margin_seconds"] = math.floor(margin)
            rows.append(row)
        if not any(row["day"] and _date(row["day"]) >= as_of for row in rows):
            raise ValueError("no usable future dates in the bounded algorithm window")
        view = dict(version=1,scope="synthetic",engine_sha256=self.engine,source_sha256=self.scope_sha,
                    location="delhi",timezone="Asia/Kolkata",guard_seconds=300,publisher_seconds=90,
                    sunrise_models=SUNRISE_MODELS,first=first.isoformat(),end=end.isoformat(),rule=rule,forecasts=rows)
        raw = canonical(view).encode("ascii")
        validate_bundle(raw,expected_digest=digest(raw),engine_root=_ENGINE_ROOT,
                        source_manifest=self.scope.encode("ascii"))
        profile = dict(view,scope="qualified",provenance=dict(kind="algorithm",coverage_sha256=self.scope_sha,
                       kernel_sha256=self.kernel_sha,dependency_sha256=self.dependencies))
        profile_raw = canonical(profile).encode("ascii")
        qualification = dict(version=1,evidence="algorithm",candidate_sha256=digest(canonical(forecast).encode("ascii")),
                             algorithm_contract=self.scope,profile_sha256=digest(profile_raw),
                             engine_sha256=self.engine,source_sha256=self.scope_sha)
        qualification_raw = canonical(qualification).encode("ascii")
        if len(profile_raw)>65536 or len(qualification_raw)>8192:
            raise ValueError("algorithm publication inputs exceed database contract")
        return profile_raw,qualification_raw


@contextmanager
def open_projector(raw, *, expected_sha256, evidence, kernel, wheels):
    """Open an offline projector after verifying every reviewed input pin."""
    engine = engine_digest(_ENGINE_ROOT)
    pins = _pins(_ENGINE_ROOT,kernel,wheels)
    coverage = _scope(raw,expected_sha256,evidence,pins,engine)
    metadata = json.loads((_ENGINE_ROOT/"ephemeris.json").read_bytes())
    verify_dependencies(metadata["dependencies"],wheels)
    from prototypes.panchang.astronomy import Astronomy
    from prototypes.panchang.projection import LunarProjector

    with Astronomy(Path(kernel)) as astronomy:
        yield _VerifiedProjection(raw,expected_sha256,pins,engine,coverage,LunarProjector(astronomy))
