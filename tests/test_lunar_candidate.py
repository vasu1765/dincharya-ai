from datetime import date, timedelta
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from dincharya import lunar_candidate as tool
from dincharya.lunar_persistence import canonical, digest, engine_digest, validate_bundle
from lunar_profile_fixture import ENGINE, SOURCE, artifact

ACTUAL_PROJECT = tool._project


def encoded(value):
    return canonical(value).encode("ascii")


class CandidateTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        engine = root / "engine"
        shutil.copytree(ENGINE, engine)
        self.engine = engine
        environment = patch.object(tool, "verify_dependencies")
        environment.start()
        self.addCleanup(environment.stop)
        kernel = root / "kernel"
        wheel = root / "fixture.whl"
        kernel.write_bytes(b"synthetic kernel")
        wheel.write_bytes(b"synthetic wheel")
        (engine / "ephemeris.json").write_bytes(encoded({
            "sha256": digest(kernel.read_bytes()), "dependencies": {},
            "wheel_artifacts": [{"filename": wheel.name, "sha256": digest(wheel.read_bytes())}],
        }))
        engine_patch = patch.object(tool, "_ENGINE_ROOT", engine)
        engine_patch.start()
        self.addCleanup(engine_patch.stop)
        project_patch = patch.object(tool, "_project", side_effect=self.forecasts)
        self.project = project_patch.start()
        self.addCleanup(project_patch.stop)
        self.first = date(2027, 1, 1)
        self.end = self.first + timedelta(days=100)
        self.shukla = dict(frequency="monthly", ordinal=4, month=None, convention="amanta",
                           intercalation="both", repeated="review", birth_basis="explicit_rule")
        self.krishna = dict(self.shukla, ordinal=19)
        self.coverage = dict(version=1, engine_sha256=engine_digest(engine),
                             source_sha256=digest(SOURCE), location="delhi", timezone="Asia/Kolkata",
                             guard_seconds=300, publisher_seconds=90,
                             entries=[self.entry(self.shukla), self.entry(self.krishna)])
        self.pins = dict(source_manifest=SOURCE, kernel=kernel, wheels={wheel.name: wheel},
                         as_of=self.first)

    def entry(self, rule):
        return dict(rule=rule, first=self.first.isoformat(), end=self.end.isoformat(), evidence="partial")

    def options(self, **changes):
        raw = encoded(self.coverage)
        return dict(self.pins, coverage=raw, coverage_digest=digest(raw)) | changes

    def forecasts(self, rule, first, end, kernel):
        for index, reason in enumerate(("single_sunrise", "skipped_at_sunrise", "repeated_requires_policy",
                                        "boundary_uncertainty", "sunrise_models_disagree"), 1):
            ordinal = rule["ordinal"]
            anchor = first + timedelta(days=index*3 + (ordinal > 15))
            identity = dict(version=2, convention=rule["convention"], month=rule["month"] or "chaitra",
                            intercalation="ordinary", lunation_cycle=index,
                            paksha="shukla" if ordinal <= 15 else "krishna", tithi=(ordinal-1)%15+1)
            yield SimpleNamespace(calendar_key=canonical(identity), anchor=anchor,
                                  date=anchor if index == 1 else None, reason=reason,
                                  minimum_margin_seconds=300.125 if index == 1 else None)

    def generate(self, rule=None, **changes):
        return tool.prepare_projected(rule or self.shukla, self.first, self.end, **self.options(**changes))

    def test_deterministic_outcomes_and_admission_separation(self):
        raw, sha = self.generate()
        self.assertEqual((raw, sha), self.generate())
        envelope = json.loads(raw)
        self.assertEqual(digest(raw), sha)
        self.assertEqual(envelope["coverage_sha256"], self.options()["coverage_digest"])
        profile = envelope["profile"]
        self.assertEqual(envelope["profile_sha256"], digest(encoded(profile)))
        self.assertEqual(envelope["qualification"], "unqualified-research")
        self.assertEqual(envelope["authority"], "none")
        self.assertEqual([r["status"] for r in profile["forecasts"]],
                         ["selected", "skipped", "repeated", "guarded", "unsupported"])
        self.assertEqual(profile["forecasts"][0]["margin_seconds"], 300.125)
        with self.assertRaises(ValueError):
            validate_bundle(encoded(profile), expected_digest=digest(encoded(profile)),
                            source_manifest=SOURCE, engine_root=self.engine)

    def test_cannot_expand_rule_or_window(self):
        for changes in (dict(ordinal=5), dict(convention="purnimanta"), dict(birth_basis="sunrise"),
                        dict(frequency="annual", month="chaitra"), dict(repeated="first")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "no exact evidence"):
                self.generate(dict(self.shukla, **changes))
        with self.assertRaisesRegex(ValueError, "no exact evidence"):
            tool.prepare_projected(self.shukla, self.first, self.end + timedelta(days=1), **self.options())
        self.project.assert_not_called()

    def test_pins_and_unrecognized_claim(self):
        with self.assertRaisesRegex(ValueError, "coverage pins"):
            self.generate(source_manifest=b"different sources")
        with self.assertRaisesRegex(ValueError, "coverage digest"):
            self.generate(coverage_digest="0"*64)
        original = self.coverage["engine_sha256"]
        self.coverage["engine_sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "coverage pins"):
            self.generate()
        self.coverage["engine_sha256"] = original
        self.coverage["entries"][0]["evidence"] = "qualified"
        with self.assertRaisesRegex(ValueError, "invalid evidence"):
            self.generate()
        self.project.assert_not_called()

    def test_paired_scope_provenance_and_collisions(self):
        first, second = tool.prepare_pair(self.shukla, self.krishna, self.first, self.end, **self.options())
        self.assertEqual([json.loads(p[0])["profile"]["rule"]["ordinal"] for p in (first, second)], [4, 19])
        with self.assertRaisesRegex(ValueError, "incompatible"):
            tool.prepare_pair(self.shukla, dict(self.krishna, repeated="last"), self.first,
                              self.end, **self.options())
        changed = json.loads(second[0])
        changed["source_sha256"] = "0"*64
        with patch.object(tool, "_prepare_projected", side_effect=[first, (encoded(changed), "test")]):
            with self.assertRaisesRegex(ValueError, "conflicting.*provenance"):
                tool.prepare_pair(self.shukla, self.krishna, self.first, self.end, **self.options())
        changed = json.loads(second[0])
        changed["profile"]["forecasts"][0]["day"] = json.loads(first[0])["profile"]["forecasts"][0]["day"]
        with patch.object(tool, "_prepare_projected", side_effect=[first, (encoded(changed), "test")]):
            with self.assertRaisesRegex(ValueError, "collide"):
                tool.prepare_pair(self.shukla, self.krishna, self.first, self.end, **self.options())
        self.coverage["entries"].pop()
        with self.assertRaisesRegex(ValueError, "no exact evidence"):
            tool.prepare_pair(self.shukla, self.krishna, self.first, self.end, **self.options())

    def test_expiry_and_finite_window(self):
        with self.assertRaisesRegex(ValueError, "expired"):
            self.generate(as_of=self.end)
        for end in (self.first, self.first + timedelta(days=367)):
            with self.assertRaisesRegex(ValueError, "finite projection"):
                tool.prepare_projected(self.shukla, self.first, end, **self.options())
        self.project.assert_not_called()

    def test_boundary_margin_and_ambiguous_identity_are_rejected(self):
        rows = list(self.forecasts(self.shukla, self.first, self.end, None))
        self.project.side_effect = None
        self.project.return_value = rows
        rows[0].minimum_margin_seconds = 300
        with self.assertRaisesRegex(ValueError, "boundary-sensitive"):
            self.generate()
        rows[0].minimum_margin_seconds = 301
        rows[1].calendar_key = rows[0].calendar_key
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.generate()

    def test_original_synthetic_envelope_preserved(self):
        profile = artifact(self.first)
        profile["engine_sha256"] = engine_digest(self.engine)
        raw = encoded(profile)
        envelope, sha = tool.prepare(raw, expected_digest=digest(raw), engine_root=self.engine, **self.pins)
        self.assertEqual(json.loads(envelope)["profile"], profile)
        self.assertEqual(json.loads(envelope)["qualification"], "synthetic-only")
        self.assertEqual(digest(envelope), sha)
        self.pins["kernel"].write_bytes(b"wrong kernel")
        with self.assertRaisesRegex(ValueError, "kernel digest"):
            tool.prepare(raw, expected_digest=digest(raw), engine_root=self.engine, **self.pins)

    def test_annual_empty_and_explicit_repeat(self):
        rule = dict(self.krishna, frequency="annual", month="kartika", repeated="last",
                    birth_basis="instant")
        self.coverage["entries"].append(self.entry(rule))
        rows = list(self.forecasts(rule, self.first, self.end, None))
        rows[0].reason = "explicit_last_of_repeated"
        self.project.side_effect = None
        self.project.return_value = rows[:1]
        self.assertEqual(json.loads(self.generate(rule)[0])["profile"]["forecasts"][0]["status"],
                         "repeated_selected")
        self.project.return_value = ()
        self.assertEqual(json.loads(self.generate(rule)[0])["profile"]["forecasts"], [])

    def test_adapter_maps_rule_to_accepted_projector(self):
        import sys
        from unittest.mock import MagicMock

        astronomy = MagicMock()
        projector = Mock()
        typed_rule = Mock()
        projector.return_value.project.return_value.candidates = ()
        package = "prototypes.panchang."
        modules = {
            package + "astronomy": SimpleNamespace(Astronomy=astronomy),
            package + "projection": SimpleNamespace(LunarProjector=projector),
            package + "recurrence": SimpleNamespace(LunarRule=typed_rule),
        }
        # Fetch the actual adapter from before setUp installed the synthetic projector.
        with patch.dict(sys.modules, modules), patch.object(tool, "_project", ACTUAL_PROJECT):
            self.generate(self.krishna)
        typed_rule.assert_called_once_with("krishna", 4, "both", "amanta", None, "review", "explicit_rule")
        astronomy.assert_called_once_with(self.pins["kernel"])
        projector.return_value.project.assert_called_once_with(typed_rule.return_value, self.first, self.end)
