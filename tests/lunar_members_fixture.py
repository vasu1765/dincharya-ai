"""Invented companion profiles for the scoped multi-member rehearsal."""
from datetime import date, timedelta
import sys

from dincharya.lunar_persistence import canonical, digest, validate_bundle
from lunar_profile_fixture import ENGINE, SOURCE, artifact


def bundles(today):
    for ordinal, offsets, first, end in (
        (11, (10, 39, 401), 3, 460),
        (26, (24, 53, 415), 5, 450),
        (12, (12,), 3, 450),                 # missing companion
        (13, (13,), 3, 450),
        (13, (14,), 3, 450),                 # ambiguous member
        (28, (27,), 3, 450),
        (10, (7,), 3, 15),                   # disjoint coverage
        (25, (32,), 30, 450),
        (9, (9,), 3, 450),
        (24, (9,), 3, 450),                  # conflicting dates for distinct identities
        (8, (-1,), -5, 450),                 # exhausted member
        (23, (23,), -5, 450),
    ):
        first_day = today + timedelta(days=first)
        end_day = today + timedelta(days=end)
        bundle = artifact(today)
        bundle.update(first=first_day.isoformat(), end=end_day.isoformat())
        bundle["rule"]["ordinal"] = ordinal
        bundle["forecasts"] = [
            dict(cycle=index, month="chaitra", intercalation="ordinary",
                 anchor=day.isoformat(), day=day.isoformat(), status="selected", margin_seconds=500)
            for index, day in enumerate((today + timedelta(days=offset) for offset in offsets), 1)
        ]
        yield bundle


if __name__ == "__main__":
    print("SET SESSION AUTHORIZATION personal_lunar_publisher;")
    for bundle in bundles(date.fromisoformat(sys.argv[1])):
        raw = canonical(bundle).encode("ascii")
        checksum = digest(raw)
        validate_bundle(raw, expected_digest=checksum, engine_root=ENGINE, source_manifest=SOURCE)
        encoded = raw.decode("ascii").replace("'", "''")
        print(f"SELECT beta.admit_synthetic_lunar('{encoded}','{checksum}','{digest(SOURCE)}');")
    print("RESET SESSION AUTHORIZATION;")
