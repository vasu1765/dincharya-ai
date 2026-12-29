"""Immutable preference snapshots and proposal-only resolution.

The caller supplies authenticated ownership and independently established
capabilities. This module neither authenticates callers nor authorizes writes.
"""
from dataclasses import dataclass
import hashlib
import json
import re
from types import MappingProxyType
from typing import Mapping

VERSION = 1
MAX_BYTES = 8192
FIELDS = frozenset(("language", "location", "timezone", "lunar_convention",
                    "intercalation", "repeat_policy", "birth_basis",
                    "observance_preferences", "default_duration", "reminder_offsets"))
# Version two adds the optional learning domain and the morning message. A snapshot without these keys stays version one, byte for byte.
STUDY_FIELDS = frozenset(("enabled_domains", "learning", "morning_message"))
DOMAINS = frozenset(("adhyayan", "arogya", "vittiya"))
LEARNING_LIMITS = {"session_minutes": (5, 480), "max_sessions_per_day": (1, 6), "quiz_length": (1, 10),
                   "up_percent": (1, 100), "reset_percent": (0, 99)}
ENUMS = {
    "language": frozenset(("en", "hi", "hinglish")),
    "lunar_convention": frozenset(("amanta", "purnimanta")),
    "intercalation": frozenset(("ordinary", "adhika", "both")),
    "repeat_policy": frozenset(("review", "first", "last")),
    "birth_basis": frozenset(("instant", "sunrise")),
}
DEFAULTS = MappingProxyType({
    "language": "en", "location": "delhi", "timezone": "Asia/Kolkata",
    "repeat_policy": "review", "reminder_offsets": (),
})
REQUIRED_LUNAR = frozenset(("lunar_convention", "intercalation"))
DELHI_PROFILE = "drik-delhi-pac-corroboration-v1"


class InvalidPreference(ValueError):
    """Input is not a valid version-one preference document."""


@dataclass(frozen=True)
class Capabilities:
    """Previously reviewed capability identifiers supplied by trusted code."""
    locations: frozenset = frozenset(("delhi",))
    timezones: frozenset = frozenset(("Asia/Kolkata",))
    observances: frozenset = frozenset()
    location_profile: str = DELHI_PROFILE

    def __post_init__(self):
        for name in ("locations", "timezones", "observances"):
            value = getattr(self, name)
            if type(value) is not frozenset or any(type(v) is not str for v in value):
                raise InvalidPreference("invalid capabilities")
        # This implementation has only the Delhi profile.
        if any(not re.fullmatch(r"[a-z][a-z0-9_]{0,47}/[a-z][a-z0-9_]{0,47}@[0-9a-f]{64}", item)
               for item in self.observances):
            raise InvalidPreference("observance capability requires a reviewed profile digest")
        if self.location_profile != DELHI_PROFILE or not self.locations <= {"delhi"} or not self.timezones <= {"Asia/Kolkata"}:
            raise InvalidPreference("unqualified location capability")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidPreference("duplicate key")
        result[key] = value
    return result


def _identifier(value):
    return type(value) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,47}", value) is not None


def _learning(value):
    from dincharya.adhyayan.revision import RevisionPolicy
    if not isinstance(value, Mapping):
        raise InvalidPreference("invalid learning settings")
    result = {}
    for key, item in value.items():
        if key in LEARNING_LIMITS:
            low, high = LEARNING_LIMITS[key]
            if type(item) is not int or not low <= item <= high:
                raise InvalidPreference("invalid " + key)
            result[key] = item
        elif key == "revision_enabled" and type(item) is bool:
            result[key] = item
        elif key == "revision_intervals" and type(item) in (list, tuple):
            result[key] = tuple(item)
        elif key == "study_windows" and type(item) in (list, tuple) and len(item) <= 14:
            windows = []
            for window in item:
                if type(window) not in (list, tuple) or len(window) != 3:
                    raise InvalidPreference("invalid study window")
                days, first, last = window
                if (type(days) not in (list, tuple) or not days or list(days) != sorted(set(days))
                        or any(type(n) is not int or not 0 <= n <= 6 for n in days)
                        or any(type(t) is not str or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t) for t in (first, last))
                        or first >= last):
                    raise InvalidPreference("invalid study window")
                windows.append((tuple(days), first, last))
            result[key] = tuple(windows)
        else:
            raise InvalidPreference("invalid learning settings")
    try:
        RevisionPolicy.from_settings(result)
    except ValueError as exc:
        raise InvalidPreference(str(exc)) from None
    return MappingProxyType(result)


def _validate(settings):
    if not isinstance(settings, Mapping) or set(settings) - FIELDS - STUDY_FIELDS:
        raise InvalidPreference("unknown settings")
    result = {}
    for key, value in settings.items():
        if key == "learning":
            result[key] = _learning(value)
        elif key == "enabled_domains":
            if type(value) not in (list, tuple) or list(value) != sorted(set(value) & DOMAINS):
                raise InvalidPreference("invalid enabled_domains")
            result[key] = tuple(value)
        elif key == "morning_message":
            if type(value) is not str or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
                raise InvalidPreference("invalid morning_message")
            result[key] = value
        elif value is None:
            result[key] = None
        elif key in ENUMS:
            if type(value) is not str or value not in ENUMS[key]:
                raise InvalidPreference("invalid " + key)
            result[key] = value
        elif key == "default_duration":
            if type(value) is not int or not 1 <= value <= 1440:
                raise InvalidPreference("invalid default_duration")
            result[key] = value
        elif key == "reminder_offsets":
            if type(value) not in (list, tuple) or len(value) > 9 or any(
                    type(item) is not int or not 0 <= item <= 10080 for item in value):
                raise InvalidPreference("invalid reminder_offsets")
            if len(set(value)) != len(value):
                raise InvalidPreference("duplicate reminder offsets")
            result[key] = tuple(sorted(value))
        elif key == "location":
            if not _identifier(value):
                raise InvalidPreference("invalid location")
            result[key] = value
        elif key == "timezone":
            if type(value) is not str or not re.fullmatch(r"[A-Za-z_]+/[A-Za-z_]+", value):
                raise InvalidPreference("invalid timezone")
            result[key] = value
        elif key == "observance_preferences":
            if not isinstance(value, Mapping) or len(value) > 16:
                raise InvalidPreference("invalid observance preferences")
            if any(not _identifier(k) or not _identifier(v) for k, v in value.items()):
                raise InvalidPreference("invalid observance profile")
            result[key] = MappingProxyType(dict(sorted(value.items())))
    return MappingProxyType(result)


def _plain(value):
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    return value


@dataclass(frozen=True, init=False)
class PreferenceSnapshot:
    schema_version: int
    revision: int
    owner_scope: str
    settings: Mapping

    def __init__(self, *, owner_scope, revision, settings, schema_version=None):
        validated = _validate(settings)
        expected = VERSION + bool(STUDY_FIELDS & set(validated))
        schema_version = expected if schema_version is None else schema_version
        if type(schema_version) is not int or schema_version != expected:
            raise InvalidPreference("unsupported schema version")
        if type(revision) is not int or not 0 <= revision < 2**63:
            raise InvalidPreference("invalid revision")
        if type(owner_scope) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", owner_scope):
            raise InvalidPreference("invalid injected owner scope")
        object.__setattr__(self, "schema_version", schema_version)
        object.__setattr__(self, "revision", revision)
        object.__setattr__(self, "owner_scope", owner_scope)
        object.__setattr__(self, "settings", validated)
        if len(self.canonical_bytes()) > MAX_BYTES:
            raise InvalidPreference("snapshot too large")

    @classmethod
    def from_json(cls, raw, *, owner_scope):
        if type(raw) not in (str, bytes):
            raise InvalidPreference("invalid document")
        try:
            if len(raw.encode("utf-8") if isinstance(raw, str) else raw) > MAX_BYTES:
                raise InvalidPreference("snapshot too large")
            value = json.loads(raw, object_pairs_hook=_pairs)
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise InvalidPreference("invalid document") from exc
        if type(value) is not dict or set(value) != {"schema_version", "revision", "settings"}:
            raise InvalidPreference("invalid document fields")
        return cls(owner_scope=owner_scope, **value)

    def settings_json(self):
        return json.dumps(_plain(self.settings), sort_keys=True, separators=(",", ":"), ensure_ascii=True)

    def wire_bytes(self):
        document = {"schema_version": self.schema_version, "revision": self.revision,
                    "settings": _plain(self.settings)}
        return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")

    def canonical_bytes(self):
        document = {"schema_version": self.schema_version, "revision": self.revision,
                    "owner_scope": self.owner_scope, "settings": _plain(self.settings)}
        return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")

    def digest(self):
        return hashlib.sha256(self.canonical_bytes()).hexdigest()


@dataclass(frozen=True)
class Clarification:
    field: str
    reason: str


@dataclass(frozen=True)
class Resolution:
    owner_scope: str
    snapshot_digest: str
    settings: Mapping
    sources: Mapping
    clarifications: tuple[Clarification, ...]


def resolve(snapshot, explicit, *, owner_scope, capabilities, lunar=False, event_derived=False, observance=None):
    """Resolve new-proposal settings, with no calendar or write authorization.

    An absent key is unset. Explicit None overrides a stored value, including
    a duration, and is retained in the result. An empty offset list is silent.
    """
    if not isinstance(snapshot, PreferenceSnapshot) or owner_scope != snapshot.owner_scope:
        raise InvalidPreference("owner scope mismatch")
    if not isinstance(capabilities, Capabilities) or type(lunar) is not bool or type(event_derived) is not bool:
        raise InvalidPreference("invalid resolution context")
    request = _validate(explicit)
    if len(json.dumps(_plain(request), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("ascii")) > MAX_BYTES:
        raise InvalidPreference("request too large")
    effective = {}
    sources = {}
    for key in sorted(FIELDS):
        if key in request:
            effective[key], sources[key] = request[key], "explicit"
        elif key in snapshot.settings:
            effective[key], sources[key] = snapshot.settings[key], "preference"
        elif key in DEFAULTS:
            effective[key], sources[key] = DEFAULTS[key], "default"
        else:
            effective[key], sources[key] = None, "unset"
    issues = []
    if effective["location"] not in capabilities.locations:
        issues.append(Clarification("location", "unqualified_location"))
    if effective["timezone"] not in capabilities.timezones:
        issues.append(Clarification("timezone", "unqualified_timezone"))
    profiles = effective["observance_preferences"]
    if observance is not None and profiles and observance in profiles:
        profile_prefix = observance + "/" + profiles[observance] + "@"
        if not any(item.startswith(profile_prefix) for item in capabilities.observances):
            issues.append(Clarification("observance_preferences", "unqualified_observance:" + observance))
    if lunar:
        for key in sorted(REQUIRED_LUNAR | ({"birth_basis"} if event_derived else set())):
            if effective[key] is None:
                issues.append(Clarification(key, "selection_required"))
    return Resolution(owner_scope, snapshot.digest(), MappingProxyType(effective),
                      MappingProxyType(sources), tuple(issues))
