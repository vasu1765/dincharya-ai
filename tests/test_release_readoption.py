"""The owner's M2 release re-adoption extends, and never rewrites, the reviewed source disposition."""
import hashlib
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ADOPTION = runpy.run_path(str(ROOT / "scripts/review-source-adoption.py"))
RECORD = ROOT / "docs/m2-release-readoption.json"


class ReleaseReadoptionTests(unittest.TestCase):
    def test_closeout_passes_on_the_accepted_bytes_with_the_pinned_record(self):
        ADOPTION["verify_closeout"]()
        self.assertEqual(hashlib.sha256(RECORD.read_bytes()).hexdigest(), ADOPTION["RELEASE_READOPTION_SHA256"])

    def test_record_covers_exactly_the_changed_adopted_files_from_their_reviewed_bytes(self):
        reviewed = {a["path"]: a for a in json.loads((ROOT / "docs/evidence/m2-source-disposition.json").read_text())["artifacts"]}
        changed = {path for path, a in reviewed.items()
                   if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != a["current_sha256"]}
        rows = json.loads(RECORD.read_text())["readoptions"]
        self.assertEqual({r["path"] for r in rows}, changed)
        for row in rows:
            self.assertEqual(row["prior_sha256"], reviewed[row["path"]]["current_sha256"])
            self.assertEqual(row["sha256"], hashlib.sha256((ROOT / row["path"]).read_bytes()).hexdigest())

    def test_an_unpinned_or_altered_record_is_refused(self):
        with patch.dict(ADOPTION["release_readoptions"].__globals__, {"RELEASE_READOPTION_SHA256": "0" * 64}):
            with self.assertRaisesRegex(ValueError, "re-adoption changed"):
                ADOPTION["verify_closeout"]()

    def test_the_original_owner_package_stays_byte_identical(self):
        body = (ROOT / "docs/evidence/m2-source-disposition.json").read_bytes()
        self.assertEqual(hashlib.sha256(body).hexdigest(), ADOPTION["OWNER_PACKAGE_SHA256"])


if __name__ == "__main__":
    unittest.main()
