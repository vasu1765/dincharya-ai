"""Calendar fixture readiness from REPOSITORY files only (no provisioning location is ever read)."""
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCOPE_SHA = "c42d4cdfed7ffa8a3bf795a4272d2cea59f1a8d80aa5d65b9db77056e6de2f49"


def status(repo=REPO):
    eph = json.loads((repo / "prototypes/panchang/ephemeris.json").read_text())
    inv = json.loads((repo / "docs/evidence/forecast-2027/inventory.json").read_text())
    pins = {"kernel": {"filename": eph["filename"], "sha256": eph["sha256"], "size_bytes": eph["size_bytes"]},
            "wheels": {w["filename"]: w["sha256"] for w in eph["wheel_artifacts"]}}
    present = sorted(p.name for p in repo.rglob("*") if p.is_file() and (p.name == eph["filename"] or p.name.endswith(".whl")))
    return {"generator": "tests/calendar_publication_inventory.py (explicit half-open window, at most 366 days)",
            "scope_sha256": SCOPE_SHA, "engine_sha256": inv["engine_sha256"],
            "windows": {"incident": {"first": "2026-12-04", "end_exclusive": "2027-03-16",
                                     "inventory_hashes": "NOT in the repository (regenerate with the generator; hashes unrecorded)"},
                        "forecast-2027": {"first": inv["window"]["first"], "end_exclusive": inv["window"]["end_exclusive"],
                                          "inventory_file": "docs/evidence/forecast-2027/inventory.json",
                                          "file_hashes": len(inv["files"]), "outcomes": inv["outcomes"]}},
            "pins": pins, "pin_count": 1 + len(pins["wheels"]), "assets_in_repository": present,
            "assets_available": bool(present) and len(present) >= 1 + len(pins["wheels"]),
            "pan_success": "BLOCKED until the owner provisions the kernel and six wheels"}
