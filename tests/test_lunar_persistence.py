from datetime import date
import unittest

from dincharya.lunar_intent import Clarify
from dincharya.lunar_persistence import canonical, digest, parse_command, validate_bundle
from lunar_profile_fixture import ENGINE, SOURCE, artifact


class LunarArtifactTest(unittest.TestCase):
    def check_bundle(self, bundle):
        raw = canonical(bundle).encode("ascii")
        return validate_bundle(raw, expected_digest=digest(raw), engine_root=ENGINE, source_manifest=SOURCE)

    def test_two_finite_rules_keep_all_forecast_dispositions(self):
        monthly = self.check_bundle(artifact(date(2026, 1, 1)))
        annual = self.check_bundle(artifact(date(2026, 1, 1), annual=True))
        self.assertEqual(monthly["rule"]["ordinal"], 14)
        self.assertEqual(annual["rule"]["ordinal"], 18)
        self.assertEqual({r["status"] for r in monthly["forecasts"]},
                         {"selected", "skipped", "repeated", "guarded", "unsupported"})
        self.assertEqual(annual["forecasts"][1]["status"], "repeated_selected")

    def test_rejects_tampering_duplicate_keys_and_unreviewed_manifest(self):
        raw = canonical(artifact(date(2026, 1, 1))).encode("ascii")
        for altered, expected, source in ((raw, "0"*64, SOURCE), (raw, digest(raw), b"other"),
                                           (raw.replace(b'"version":1', b'"version":1,"version":1'),
                                            None, SOURCE)):
            with self.subTest(expected=expected), self.assertRaises(ValueError):
                validate_bundle(altered, expected_digest=expected or digest(altered),
                                engine_root=ENGINE, source_manifest=source)

    def test_rejects_unsupported_artifact_overrides(self):
        for key, value in (("scope", "production"), ("engine_sha256", "1"*64),
                           ("location", "mumbai"), ("guard_seconds", 299), ("publisher_seconds", 91),
                           ("end", "2029-01-01")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check_bundle(artifact(date(2026, 1, 1)) | {key: value})

    def test_identity_and_withholding_invariants(self):
        for change in ({"cycle": 2}, {"margin_seconds": 300}, {"status": "guarded"},
                       {"day": "2028-01-01"}, {"intercalation": "adhika"},
                       {"status": "repeated_selected"}):
            bundle = artifact(date(2026, 1, 1))
            bundle["forecasts"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check_bundle(bundle)

    def test_command_requires_exact_profile_and_explicit_approval_mode(self):
        profile = "a"*64
        self.assertEqual(parse_command(f"/lunar-rule {profile} first 06:30 Test; duration 60; at start"),
                         (profile, "first", "06:30", "Test", 60, [0]))
        for bad in (f"/lunar-rule {profile} 06:30 Test",
                    f"/lunar-rule {profile} auto 25:00 Test",
                    f"/lunar-rule {profile} auto 06:30 Test; duration 0"):
            with self.subTest(bad=bad), self.assertRaises(Clarify):
                parse_command(bad)
