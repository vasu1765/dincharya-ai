"""One verified offline astronomy context per candidate or reproduction pass."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import json

from dincharya.lunar_candidate import _ENGINE_ROOT, _pins, _prepare_projected, _project_with
from dincharya.lunar_environment import verify_dependencies
from dincharya.lunar_qualification import _qualify


@dataclass
class _VerifiedProjection:
    pins: tuple
    projector: object

    def project(self, rule, first, end):
        return _project_with(self.projector, rule, first, end)


@contextmanager
def verified_batch(*, kernel, wheels, coverage, coverage_digest, source_manifest, as_of):
    """Verify the installed payloads before importing astronomy in a fresh process.

    Keep the cache and pins confined to the context. Use separate processes for
    preparation and qualification so each verifies and recalculates independently.
    """
    pins = _pins(_ENGINE_ROOT, kernel, wheels)
    metadata = json.loads((_ENGINE_ROOT / "ephemeris.json").read_bytes())
    verify_dependencies(metadata["dependencies"], wheels)
    from prototypes.panchang.astronomy import Astronomy
    from prototypes.panchang.projection import LunarProjector

    with Astronomy(Path(kernel)) as astronomy:
        batch = _VerifiedProjection(pins, LunarProjector(astronomy))
        common = dict(coverage=coverage, coverage_digest=coverage_digest, source_manifest=source_manifest,
                      kernel=kernel, wheels=wheels, as_of=as_of)

        def prepare(rule, first, end):
            return _prepare_projected(rule, first, end, verify_environment=False, _batch=batch, **common)

        def qualify(candidate, inventory, *, candidate_digest, inventory_digest):
            return _qualify(candidate, inventory, candidate_digest=candidate_digest,
                            inventory_digest=inventory_digest, _batch=batch, **common)

        yield astronomy, prepare, qualify
