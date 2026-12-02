"""Offline synthetic candidate envelope. No runtime admission authority."""
from datetime import date
import json
from pathlib import Path

from dincharya.lunar_persistence import canonical, digest, validate_bundle


def prepare(raw, *, expected_digest, engine_root, source_manifest, kernel, wheels, as_of):
    if type(as_of) is not date:
        raise ValueError("explicit evaluation date required")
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
    bundle = validate_bundle(raw, expected_digest=expected_digest, engine_root=root,
                             source_manifest=source_manifest)
    if date.fromisoformat(bundle["end"]) <= as_of:
        raise ValueError("candidate expired")
    envelope = {"version": 1, "authority": "none", "qualification": "synthetic-only",
                "profile_sha256": expected_digest, "engine_sha256": bundle["engine_sha256"],
                "source_sha256": digest(source_manifest), "kernel_sha256": metadata["sha256"],
                "dependency_sha256": {entry["filename"]: entry["sha256"] for entry in pins},
                "profile": bundle}
    data = canonical(envelope).encode("ascii")
    return data, digest(data)
