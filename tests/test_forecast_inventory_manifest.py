"""PAN-10: the recorded next forecast window is finite, continuous, pinned and complete."""
from datetime import date
import json
import re
from pathlib import Path
import unittest

from calendar_publication_inventory import INCIDENT_WINDOW

MANIFEST = Path(__file__).resolve().parents[1] / "docs/evidence/forecast-2027/inventory.json"


class ForecastManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(MANIFEST.read_text())

    def test_window_is_bounded_and_continuous(self):
        window = self.manifest["window"]
        first, end = date.fromisoformat(window["first"]), date.fromisoformat(window["end_exclusive"])
        self.assertEqual(first, INCIDENT_WINDOW[1])
        self.assertEqual(window["previous_end_exclusive"], INCIDENT_WINDOW[1].isoformat())
        self.assertEqual(end, date(2028, 1, 1))
        self.assertLessEqual((end - first).days, 366)
        self.assertTrue(first <= date.fromisoformat(self.manifest["last_day"]) < end)

    def test_pins_policy_and_completeness(self):
        m = self.manifest
        self.assertEqual((m["evidence"], m["scope_sha256"]),
                         ("algorithm", "c42d4cdfed7ffa8a3bf795a4272d2cea59f1a8d80aa5d65b9db77056e6de2f49"))
        expected = {f"{c}-{o:02d}.{kind}" for c in ("amanta", "purnimanta") for o in range(1, 31)
                    for kind in ("profile", "qualification")}
        self.assertEqual(set(m["files"]), expected)
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", v) for v in m["files"].values()))
        self.assertGreater(m["min_margin_seconds"], 300)
        self.assertEqual(sum(m["outcomes"].values()), 592)


if __name__ == "__main__":
    unittest.main()
