"""The owner's M2 release re-adoption extends, and never rewrites, the reviewed source disposition."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ADOPTION = runpy.run_path(str(ROOT / "scripts/review-source-adoption.py"))
RECORD = ROOT / "docs/m2-release-readoption.json"
PROPOSAL = ROOT / "docs/evidence/m2-source-disposition.json"


def accepted_bytes(record, path):
    return subprocess.check_output(["git", "show", f"{record['accepted_revision']}:{path}"], cwd=ROOT)


class ReleaseReadoptionTests(unittest.TestCase):
    def test_closeout_passes_on_the_accepted_bytes_with_the_pinned_record(self):
        self.assertEqual(hashlib.sha256(RECORD.read_bytes()).hexdigest(), ADOPTION["RELEASE_READOPTION_SHA256"])
        record = json.loads(RECORD.read_bytes())
        paths = {row["path"] for row in json.loads(PROPOSAL.read_bytes())["artifacts"]}
        migrations = ROOT / "docs/evidence/m2-adopted-migrations.sha256"
        paths.update(line.split("  ", 1)[1] for line in migrations.read_text().splitlines())
        with TemporaryDirectory() as tmp:
            snapshot = Path(tmp).resolve()
            for name in sorted(paths):
                path = snapshot / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(accepted_bytes(record, name))
            for path in (RECORD, PROPOSAL, migrations, ROOT / "docs/m2-integrated-owner-decisions.json",
                         ROOT / "docs/daily-release.sha256"):
                target = snapshot / path.relative_to(ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
            with patch.dict(ADOPTION["verify_closeout"].__globals__, {"ROOT": snapshot}):
                ADOPTION["verify_closeout"]()
                self.assertEqual(ADOPTION["UNLOCKED"], {"dincharya/recurring_intent.py", "dincharya/beta_preview.py", "tests/test_beta_cycle1.py"})
                reviewed = [row["path"] for row in json.loads(PROPOSAL.read_bytes())["artifacts"]]
                for name in reviewed:                   # the three unlocked files may change, each of the other 69 may not
                    with self.subTest(path=name):
                        original = (snapshot / name).read_bytes()
                        (snapshot / name).write_bytes(original + b"\n")
                        if name in ADOPTION["UNLOCKED"]:
                            ADOPTION["verify_closeout"]()
                        else:
                            with self.assertRaisesRegex(ValueError, "artifact bytes changed"):
                                ADOPTION["verify_closeout"]()
                        (snapshot / name).write_bytes(original)

    def test_record_covers_exactly_the_changed_adopted_files_from_their_reviewed_bytes(self):
        reviewed = {a["path"]: a for a in json.loads(PROPOSAL.read_bytes())["artifacts"]}
        record = json.loads(RECORD.read_bytes())
        accepted = {path: hashlib.sha256(accepted_bytes(record, path)).hexdigest() for path in reviewed}
        changed = {path for path, digest in accepted.items() if digest != reviewed[path]["current_sha256"]}
        rows = record["readoptions"]
        self.assertEqual({r["path"] for r in rows}, changed)
        for row in rows:
            self.assertEqual(row["prior_sha256"], reviewed[row["path"]]["current_sha256"])
            self.assertEqual(row["sha256"], accepted[row["path"]])

    def test_an_unpinned_or_altered_record_is_refused(self):
        with patch.dict(ADOPTION["release_readoptions"].__globals__, {"RELEASE_READOPTION_SHA256": "0" * 64}):
            with self.assertRaisesRegex(ValueError, "re-adoption changed"):
                ADOPTION["verify_closeout"]()

    def test_the_original_owner_package_stays_byte_identical(self):
        body = (ROOT / "docs/evidence/m2-source-disposition.json").read_bytes()
        self.assertEqual(hashlib.sha256(body).hexdigest(), ADOPTION["OWNER_PACKAGE_SHA256"])


if __name__ == "__main__":
    unittest.main()
