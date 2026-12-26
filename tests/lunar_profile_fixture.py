"""Invented calendars for unit tests and the separately scoped PG17 runner."""
from datetime import date, timedelta
from pathlib import Path
import sys

from dincharya.lunar_persistence import canonical, digest, engine_digest, validate_bundle

ENGINE = Path(__file__).resolve().parents[1] / "prototypes" / "panchang"
SOURCE = b"LUN-001 invented dates and identities. No astronomical observations."


def artifact(today, *, annual=False):
    first = today + timedelta(days=2)
    monthly = "monthly" if not annual else "annual"
    values = [(7, "selected", 301), (37, "skipped", None),
              (66, "repeated", None), (96, "guarded", None), (126, "unsupported", None),
              (201, "selected", 500), (401, "selected", 500)]
    if annual:
        values = [(12, "selected", 301), (42, "repeated_selected", 500)]
    rows = []
    for cycle, (offset, status, margin) in enumerate(values, 1):
        anchor = (today + timedelta(days=offset)).isoformat()
        rows.append(dict(cycle=cycle, month="chaitra", intercalation="ordinary",
                         anchor=anchor, day=anchor if margin else None, status=status, margin_seconds=margin))
    return dict(version=1, scope="synthetic", engine_sha256=engine_digest(ENGINE), source_sha256=digest(SOURCE),
                location="delhi", timezone="Asia/Kolkata", guard_seconds=300, publisher_seconds=90,
                sunrise_models=["upper_limb_50", "pac_47_hypothesis"], first=first.isoformat(),
                end=(today+timedelta(days=450)).isoformat(),
                rule=dict(frequency=monthly, ordinal=18 if annual else 14,
                          month="chaitra" if annual else None, convention="amanta" if annual else "purnimanta",
                          intercalation="ordinary", repeated="first" if annual else "review",
                          birth_basis="instant" if annual else "explicit_rule"),
                forecasts=rows)


if __name__ == "__main__":
    today = date.fromisoformat(sys.argv[1])
    print("SET SESSION AUTHORIZATION personal_lunar_publisher;")
    for annual in (False, True):
        bundle = artifact(today, annual=annual)
        raw = canonical(bundle).encode("ascii")
        checksum = digest(raw)
        validate_bundle(raw, expected_digest=checksum, engine_root=ENGINE, source_manifest=SOURCE)
        # Exact known fixture alphabet and explicit SQL quoting.
        encoded = raw.decode("ascii").replace("'", "''")
        print(f"SELECT beta.admit_synthetic_lunar('{encoded}','{checksum}','{digest(SOURCE)}');")
    print("RESET SESSION AUTHORIZATION;")
