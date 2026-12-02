from copy import deepcopy
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from dincharya.lunar_environment import verify_dependencies
from dincharya.lunar_persistence import digest
from dincharya.lunar_qualification import qualify
from lunar_qualification_fixture import SOURCE, encoded, fixture_reproduction, reviewed_inputs


class QualificationTest(unittest.TestCase):
    def setUp(self):
        self.today = date(2027, 1, 1)
        self.candidate, self.inventory, self.coverage = reviewed_inputs(self.today)
        self.reproduction = deepcopy(self.candidate)

    def review(self, **overrides):
        a, b = encoded(self.candidate), encoded(self.inventory)
        kwargs = dict(candidate_digest=digest(a), inventory_digest=digest(b), coverage=self.coverage,
                      coverage_digest=digest(self.coverage), source_manifest=SOURCE, as_of=self.today)
        with fixture_reproduction(self.reproduction) as pins:
            return qualify(a, b, **(kwargs | pins | overrides))

    def test_deterministic_publication_inputs_bind_both_digests(self):
        profile, qualification = self.review()
        self.assertEqual((profile, qualification), self.review())
        reviewed = json.loads(qualification)
        self.assertEqual(reviewed["profile_sha256"], digest(profile))
        self.assertEqual(reviewed["candidate_sha256"], digest(encoded(self.candidate)))
        self.assertEqual(reviewed["inventory_sha256"], digest(encoded(self.inventory)))
        self.assertEqual(json.loads(profile)["scope"], "qualified")

    def test_review_rejects_unpinned_or_wrong_inputs(self):
        for field in ("inventory_digest", "candidate_digest"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,"digest"):
                self.review(**{field:"0"*64})
        with self.assertRaisesRegex(ValueError,"provenance"):
            self.review(source_manifest=b"different")
        self.candidate["engine_sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError,"provenance"):
            self.review()

    def test_partial_expired_and_wrong_scope_fail(self):
        with self.assertRaisesRegex(ValueError,"expired"):
            self.review(as_of=self.today+timedelta(days=60))
        self.inventory["scope"]["rule"] = dict(self.inventory["scope"]["rule"], ordinal=12)
        with self.assertRaisesRegex(ValueError,"scope"):
            self.review()
        self.inventory["evidence"] = "partial"
        with self.assertRaisesRegex(ValueError,"direct"):
            self.review()

    def test_agreeing_incomplete_candidate_and_inventory_fail_reprojection(self):
        original_candidate, original_inventory = self.candidate, self.inventory
        for index, label in ((0, "selected"), (-1, "withheld")):
            with self.subTest(label=label):
                candidate = deepcopy(original_candidate)
                inventory = deepcopy(original_inventory)
                candidate["profile"]["forecasts"].pop(index)
                inventory["outcomes"].pop(index)
                candidate["profile_sha256"] = digest(encoded(candidate["profile"]))
                self.candidate, self.inventory = candidate, inventory
                with self.assertRaisesRegex(ValueError, "complete verified ordered reprojection"):
                    self.review()

    def test_conservative_margin_and_stable_identity(self):
        self.candidate["profile"]["forecasts"][0]["margin_seconds"] = 300.9
        self.candidate["profile_sha256"] = digest(encoded(self.candidate["profile"]))
        with self.assertRaisesRegex(ValueError,"margin"):
            self.review()
        self.candidate["profile"]["forecasts"][0]["margin_seconds"] = 301.9
        self.candidate["profile"]["forecasts"][1]["cycle"] = 1
        self.candidate["profile_sha256"] = digest(encoded(self.candidate["profile"]))
        self.inventory["outcomes"][1]["cycle"] = 1
        with self.assertRaisesRegex(ValueError,"duplicate"):
            self.review()

    def test_pair_shares_publication_provenance_with_distinct_identities(self):
        left = json.loads(self.review()[0])
        self.candidate, self.inventory, self.coverage = reviewed_inputs(self.today, 26)
        self.reproduction = deepcopy(self.candidate)
        right = json.loads(self.review()[0])
        self.assertEqual(left["provenance"], right["provenance"])
        self.assertEqual(right["rule"]["ordinal"]-left["rule"]["ordinal"],15)
        self.assertNotEqual(left["forecasts"][0]["day"],right["forecasts"][0]["day"])


class EnvironmentTest(unittest.TestCase):
    def test_hash_matching_wheel_does_not_excuse_installed_or_import_mismatch(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "invented_dependency"
            package.mkdir()
            installed = package / "__init__.py"
            installed.write_bytes(b"# verified source")
            wheel = root / "invented_dependency-1.0-py3-none-any.whl"
            with ZipFile(wheel,"w") as archive:
                archive.writestr("invented_dependency/__init__.py",installed.read_bytes())
            wheels = {wheel.name:wheel}
            expected = {"invented_dependency":"1.0"}
            dist = SimpleNamespace(version="1.0",locate_file=lambda name: root / name)
            spec = SimpleNamespace(origin=str(installed),submodule_search_locations=[str(package)])
            with patch("dincharya.lunar_environment.metadata.distribution",return_value=dist), \
                 patch("dincharya.lunar_environment.util.find_spec",return_value=spec):
                verify_dependencies(expected,wheels)
                spec.origin = str(root / "shadow.py")
                with self.assertRaisesRegex(ValueError,"import path"):
                    verify_dependencies(expected,wheels)
                installed.write_bytes(b"# changed installation")
                with self.assertRaisesRegex(ValueError,"installed.*bytes"):
                    verify_dependencies(expected,wheels)
