"""Immutable, precomputed public calendar inputs for disposable functional testing."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from .target import refuse

MANIFEST = "tools/uat/isolated/lunar-functional-manifest.json"
FORECAST = "docs/evidence/forecast-2027/inventory.json"
REHEARSAL = "docs/evidence/algorithm/rehearsal.json"
ADHIKA = "docs/evidence/algorithm/adhika.json"
KERNEL = "prototypes/panchang/ephemeris.json"
SCOPE = "docs/evidence/algorithm/scope.json"
HISTORICAL = "prototypes/panchang/historical-references.json"
HISTORICAL_ANNUAL = "prototypes/panchang/personal-annual-references.json"
INDEPENDENT = "prototypes/panchang/independent-calendar-references.json"
CAL006 = "docs/evidence/cal006/matrix.json"
CAL007 = "docs/evidence/cal007/matrix.json"
MONTHS = "prototypes/panchang/month-references.json"
REVIEW_PINS = "docs/evidence/lunar-functional/review-pins.json"
HISTORICAL_EXPECTATIONS = "tools/uat/isolated/lunar-historical-expectations.json"
SOURCE_PINS = (FORECAST, REHEARSAL, ADHIKA, KERNEL, SCOPE, HISTORICAL, HISTORICAL_ANNUAL, INDEPENDENT,
               CAL006, CAL007, MONTHS, HISTORICAL_EXPECTATIONS)
HEX = re.compile(r"[0-9a-f]{64}")

INCIDENT = ("2026-12-04", "2027-03-16")
NEXT = ("2027-03-16", "2028-01-01")
# Published artifact expectations: every selected date in the pinned incident profiles, including dates
# that have elapsed before a successor fixture clock begins. These never change with the clock.
INCIDENT_SHUKLA = ("2026-12-20", "2027-01-19", "2027-02-17")
INCIDENT_KRISHNA = ("2027-01-03", "2027-02-02")
# Delhi civil sunrise expectations from the repository-pinned Drik grids and CAL-006.
INCIDENT_REPEAT = "2027-03-03"
# Successor clock (IST, half open). Dates inside this window would be ambiguous (past or future depending
# on the test start), so none may exist among the fixed positive dates.
FIXTURE_CLOCK = (date(2026, 12, 21), date(2027, 1, 3))
# Future materialization expectations: occurrences that remain strictly future at every start time within
# FIXTURE_CLOCK. Elapsed published dates (20 Dec 2026) are neither previewed nor materialized.
MATERIALIZED_SHUKLA = tuple(day for day in INCIDENT_SHUKLA if date.fromisoformat(day) >= FIXTURE_CLOCK[1])
MATERIALIZED_KRISHNA = tuple(day for day in INCIDENT_KRISHNA if date.fromisoformat(day) >= FIXTURE_CLOCK[1])
# Overlapping negative profile: begins on the first clock day and as_of equals that day.
OVERLAP = (FIXTURE_CLOCK[0].isoformat(), "2027-02-01")


def digest(raw):
    return sha256(raw).hexdigest()


def read(repo, relative):
    relative = Path(relative)
    refuse(relative.is_absolute() or ".." in relative.parts, "invalid lunar fixture path")
    path = repo / relative
    refuse(any(p.is_symlink() for p in (path, *path.parents) if p != repo and repo in p.parents),
           "lunar fixture path must be regular candidate source")
    return path.read_bytes()


def load_manifest(repo):
    return json.loads(read(repo, MANIFEST))


def plan_inputs(repo):
    manifest = load_manifest(repo)
    inputs = {"case_manifest_sha256": digest(read(repo, MANIFEST)), "mandatory_cases": manifest["cases"],
              "calendar_source_pins": {p: digest(read(repo, p)) for p in SOURCE_PINS},
              "fixture_clock_ist_half_open": [day.isoformat() for day in FIXTURE_CLOCK]}
    try:
        review_raw = read(repo, REVIEW_PINS)
        raw, _, _ = load(repo, manifest, review_raw=review_raw)
    except FileNotFoundError:
        return inputs | {"fixture_index_sha256": None,
                         "fixture_blocker": "Independent lunar review pins, fixture index or a pinned input is unavailable"}
    return inputs | {"fixture_index_sha256": digest(raw), "calendar_review_pins_sha256": digest(review_raw)}


REVIEW_REFERENCE = re.compile(r"(?P<path>\S+) sha256 (?P<digest>[0-9a-f]{64}) #(?P<anchor>[a-z_]+) (?P<verdict>[A-Z]+)(?: .*)?", re.S)
REQUIRED_VERDICTS = {"incident_review": "QUALIFIED", "guard_review": "PASS", "overlap_review": "QUALIFIED"}


_REVIEWS = "docs/evidence/lunar-functional/"
# name: (record path, anchor, verdict, digest field inside the anchor, pinned artifact field)
REVIEW_IDENTITY = {
    "incident_review": (_REVIEWS + "independent-review.json", "incident_inventory", "QUALIFIED",
                        "inventory_sha256", "incident_inventory_sha256"),
    "guard_review": (_REVIEWS + "independent-review.json", "guard", "PASS",
                     "sha256", "guard_expectation_sha256"),
    "overlap_review": (_REVIEWS + "independent-review-overlap-successor.json", "overlap", "QUALIFIED",
                       "qualification_sha256", "overlap_qualification_sha256"),
}


def check_review_reference(repo, name, text, record):
    """Refuse placeholder, substituted, unqualified, missing, altered or anchorless review references.

    Each reference must resolve to the exact record, anchor and verdict of its own qualification, and the
    anchor must bind the exact non-zero pinned digest of the artifact it qualifies.
    """
    match = REVIEW_REFERENCE.fullmatch(text.strip())
    refuse(match is None or re.search(r"PENDING|PLACEHOLDER|TODO|TBD", text, re.I),
           f"{name} must be an exact qualified review reference, not a placeholder")
    want_path, want_anchor, want, digest_field, pin_field = REVIEW_IDENTITY[name]
    refuse(match["path"] != want_path or match["anchor"] != want_anchor,
           f"{name} does not reference its own qualification record and anchor")
    pinned = record[pin_field]
    refuse(not HEX.fullmatch(pinned) or pinned == "0" * 64, f"{name} pinned artifact digest is invalid")
    try:
        raw = read(repo, want_path)
    except (FileNotFoundError, NotADirectoryError):
        refuse(True, f"{name} referenced review record is missing")
    refuse(digest(raw) != match["digest"], f"{name} referenced review record differs from its pinned digest")
    review = json.loads(raw)
    anchor = review.get(want_anchor) if isinstance(review, dict) else None
    refuse(not isinstance(anchor, dict), f"{name} anchor is absent from the referenced review record")
    refuse(match["verdict"] != want or anchor.get("verdict") != want,
           f"{name} review is not {want}")
    refuse(anchor.get(digest_field) != pinned,
           f"{name} does not bind the pinned artifact digest")


def review_pins(raw, repo):
    record = json.loads(raw)
    fields = {"version", "incident_inventory_sha256", "guard_expectation_sha256", "overlap_qualification_sha256",
              "incident_review", "guard_review", "overlap_review"}
    refuse(set(record) != fields or record["version"] != 1
           or any(not isinstance(record[name], str) or not HEX.fullmatch(record[name])
                  for name in fields if name.endswith("_sha256"))
           or any(not isinstance(record[name], str) or not record[name].strip()
                  for name in ("incident_review", "guard_review", "overlap_review")),
           "independent lunar review source invalid")
    for name in REQUIRED_VERDICTS:
        check_review_reference(repo, name, record[name], record)
    return record


def check_historical(repo, historical):
    expected = json.loads(read(repo, HISTORICAL_EXPECTATIONS))
    lookup, annual = historical["lookup"], historical["annual"]
    refuse(set(lookup) != set(expected["lookups"]) or set(annual) != set(expected["annual_status"]),
           "historical fixture cases differ from independent expectations")
    for question, anchors in expected["lookups"].items():
        context = lookup[question]["context"]
        refuse(any(context[key] != anchors[key] for key in ("day", "clock"))
               or any(context["basis"][name] != basis for name, basis in anchors["basis"].items()),
               "historical basis differs from the pinned observations")
    for name, want in expected["annual_status"].items():
        refuse(annual[name]["status"] != want["status"]
               or ("selected" in want and annual[name]["candidate"]["day"] != want["selected"]),
               "historical assessment differs from the pinned observations")


def load(repo, manifest=None, *, review_raw=None):
    manifest = manifest or load_manifest(repo)
    review = review_pins(review_raw if review_raw is not None else read(repo, REVIEW_PINS), repo)
    index_path = Path(manifest["fixture_index"])
    raw = read(repo, index_path)
    index = json.loads(raw)
    refuse(set(index) != {"version", "incident_inventory_sha256", "files"} or index["version"] != 1,
           "unexpected lunar fixture index")
    base = index_path.parent
    profiles = manifest["fixture_profiles"]
    required = {f"{name}.{suffix}" for name in profiles for suffix in ("profile", "qualification")}
    required |= {"historical.json", "incident-inventory.json", "guard-expectation.json"}
    refuse(set(index["files"]) != required or not all(isinstance(value, str) and HEX.fullmatch(value)
           for value in index["files"].values()), "incomplete lunar fixture pins")
    files = {name: read(repo, base / name) for name in sorted(required)}
    refuse(any(digest(content) != index["files"][name] for name, content in files.items()),
           "lunar fixture bytes differ from review pins")
    incident = json.loads(files["incident-inventory.json"])
    refuse(digest(files["incident-inventory.json"]) != index["incident_inventory_sha256"]
           or index["incident_inventory_sha256"] != review["incident_inventory_sha256"]
           or set(incident) != {f"{convention}-{ordinal:02d}.{suffix}"
                              for convention in ("amanta", "purnimanta") for ordinal in range(1,31)
                              for suffix in ("profile", "qualification")}
           or not all(isinstance(value, str) and HEX.fullmatch(value) for value in incident.values()),
           "incident inventory must pin all 120 artifacts")
    forecast = json.loads(read(repo, FORECAST))["files"]
    refuse(index["files"]["guard-expectation.json"] != review["guard_expectation_sha256"]
           or index["files"]["negative/overlap.qualification"] != review["overlap_qualification_sha256"],
           "calendar negatives differ from independent review pins")
    check_historical(repo, json.loads(files["historical.json"]))
    guarded = json.loads(files["guard-expectation.json"])
    refuse(not re.fullmatch(r"(?:amanta|purnimanta)-(?:0[1-9]|[12][0-9]|30)", guarded["basename"])
           or f"forecast/{guarded['basename']}" in profiles,
           "guarded fixture requires a distinct reviewed forecast profile")
    for suffix in ("profile", "qualification"):
        refuse(index["files"][f"negative/guarded.{suffix}"] != forecast[f"{guarded['basename']}.{suffix}"],
               "guarded fixture differs from reviewed forecast inventory")
    evidence = {"incident": incident, "forecast": forecast}
    for name in profiles:
        group, basename = name.split("/")
        if group in evidence:
            for suffix in ("profile", "qualification"):
                filename = f"{basename}.{suffix}"
                refuse(index["files"][f"{group}/{filename}"] != evidence[group][filename],
                       "lunar fixture differs from window inventory")
        artifact, qualification = (json.loads(files[f"{name}.{suffix}"]) for suffix in ("profile", "qualification"))
        refuse(artifact["scope"] != "qualified" or artifact["provenance"]["kind"] != "algorithm"
               or qualification["evidence"] != "algorithm"
               or qualification["profile_sha256"] != index["files"][f"{name}.profile"],
               "fixture lacks bound algorithm qualification")
        if name == "negative/overlap":
            refuse((artifact["first"], artifact["end"]) != OVERLAP,
                   "overlapping fixture differs from the successor clock window")
        if group in evidence:
            convention, ordinal = basename.split("-")
            refuse((artifact["first"], artifact["end"]) != (INCIDENT if group == "incident" else NEXT)
                   or artifact["rule"] != {"frequency":"monthly", "ordinal":int(ordinal), "month":None,
                       "convention":convention, "intercalation":"ordinary", "repeated":"review", "birth_basis":"explicit_rule"},
                   "fixture differs from the exact monthly rule and half-open window")
    reviewed = json.loads(read(repo, REHEARSAL))
    for basis in ("instant", "sunrise"):
        pin, = [row for row in reviewed if row["case"] == "CAL-007 held-out mapping"
                and row["rule"]["birth_basis"] == basis and row["rule"]["convention"] == "purnimanta"]
        for suffix in ("profile", "qualification"):
            refuse(index["files"][f"annual/{basis}.{suffix}"] != pin[f"{suffix}_sha256"],
                   "historical annual fixture differs from qualification rehearsal")
    adhika, = [row for row in json.loads(read(repo, ADHIKA)) if row["kind"] == "future_algorithm_only"
               and row["rule"]["convention"] == "amanta" and row["rule"]["ordinal"] == 7]
    refuse(index["files"]["annual/adhika.profile"] != adhika["profile_sha256"]
           or index["files"]["annual/adhika.qualification"] != adhika["receipt_sha256"],
           "Adhika fixture differs from qualification rehearsal")
    return raw, index, files


def incident_expectations():
    return {
        "incident/amanta-11": (INCIDENT_SHUKLA, {}),
        "incident/amanta-26": (("2026-12-04", *INCIDENT_KRISHNA), {INCIDENT_REPEAT: "repeated"}),
        "incident/purnimanta-11": (INCIDENT_SHUKLA, {}),
        "incident/purnimanta-26": (("2026-12-04", *INCIDENT_KRISHNA), {INCIDENT_REPEAT: "repeated"}),
    }


def allow_clock(now):
    """Window in which all fixed positive dates are future at their test start times."""
    return FIXTURE_CLOCK[0] <= now.date() < FIXTURE_CLOCK[1]


# --- independent expected first occurrence (Level 2 telegram-e2e) ------------------------------------------------------
# The Level 2 lunar case asks for "every Shukla Ekadashi, Purnimanta, ordinary" at 06:00. Its first occurrence is
# produced HERE, from the reviewed fixture index data alone: the digest-verified profile `incident/purnimanta-11`
# (monthly ordinal 11, Purnimanta, ordinary, window 2026-12-04..2027-03-16) lists its selected forecast days. No
# application code, parser or database is consulted. The result is cross-checked against the repository-pinned Delhi
# sunrise expectation (INCIDENT_SHUKLA, from the pinned Drik grids and CAL-006) and the reviewed Amanta twin, so a
# single drifting file cannot define its own expectation. Without the reviewed fixture there is no expectation, and the
# executor treats the case as INCONCLUSIVE.
LUNAR_FIRST_SOURCE = "incident/purnimanta-11"
LUNAR_FIRST_TWIN = "incident/amanta-11"
LUNAR_FIRST_SPEC = "lunar-first"


def selected_days(profile):
    days = [row["day"] for row in profile["forecasts"] if row["status"] == "selected"]
    refuse(not days or days != sorted(set(days)) or any(not re.fullmatch(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]", d) for d in days),
           "reviewed forecast days malformed")
    return days


def first_date_from_files(files):
    """The first selected Shukla Ekadashi day, from reviewed fixture files (name -> bytes), on or after the end of the
    (half-open) fixture clock (so it is the first occurrence for ANY test start inside the clock window)."""
    profiles = {}
    for name in (LUNAR_FIRST_SOURCE, LUNAR_FIRST_TWIN):
        profiles[name] = json.loads(files[f"{name}.profile"])
        rule = profiles[name]["rule"]
        refuse(rule["frequency"] != "monthly" or rule["ordinal"] != 11 or rule["intercalation"] != "ordinary"
               or rule["convention"] != name.split("/")[1].split("-")[0]
               or (profiles[name]["first"], profiles[name]["end"]) != INCIDENT,
               "reviewed Shukla Ekadashi profile differs from the exact rule and window")
    primary, twin = (selected_days(profiles[n]) for n in (LUNAR_FIRST_SOURCE, LUNAR_FIRST_TWIN))
    refuse(primary[:len(INCIDENT_SHUKLA)] != list(INCIDENT_SHUKLA) or twin[:len(INCIDENT_SHUKLA)] != list(INCIDENT_SHUKLA),
           "reviewed forecast days differ from the pinned Delhi sunrise expectation")
    # Published days that elapsed before the successor clock (2026-12-20) stay historical fixture data; the first
    # occurrence the application can produce is the first selected day on or after the end of the clock window.
    future = [day for day in primary if date.fromisoformat(day) >= FIXTURE_CLOCK[1]]
    refuse(not future or future[0] != MATERIALIZED_SHUKLA[0]
           or any(date.fromisoformat(day) >= FIXTURE_CLOCK[0] for day in primary[:len(primary) - len(future)]),
           "the first occurrence is not the first materialized day after the whole fixture clock window")
    return future[0]


def expected_inputs(repo):
    """Plan input for the executor: {"expected_first_dates": {"lunar-first": ISO date}, "expected_first_dates_source": ...},
    derived only from the digest-verified fixture index (`load` re-verifies every byte against the review pins)."""
    _, index, files = load(repo)
    return {"expected_first_dates": {LUNAR_FIRST_SPEC: first_date_from_files(files)},
            "expected_first_dates_source": {"profile": LUNAR_FIRST_SOURCE, "profile_sha256": index["files"][f"{LUNAR_FIRST_SOURCE}.profile"],
                                            "twin": LUNAR_FIRST_TWIN, "twin_sha256": index["files"][f"{LUNAR_FIRST_TWIN}.profile"],
                                            "pinned_expectation": list(INCIDENT_SHUKLA), "derivation": "reviewed fixture data only"}}
