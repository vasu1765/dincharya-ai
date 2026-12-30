"""Backup space review: invented files only. Nothing is deleted by the reporter."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/daily-retention.py"
review = runpy.run_path(str(SCRIPT))


class ArchiveReview(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.start = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def make(self, index, day, size=10):
        path = self.folder / (f"{index:064x}.cms")
        path.write_bytes(b"x" * size)
        stamp = (self.start + timedelta(days=day, minutes=index)).timestamp()
        os.utime(path, (stamp, stamp))
        return path

    def test_explicit_restore_survives_both_windows_and_sizes_count_only_unprotected_archives(self):
        latest = [self.make(day, day) for day in range(1, 32)]
        restored = self.make(0, -330, 20)
        old = self.make(32, -360, 90)
        (self.folder / "unrelated.txt").write_text("unrelated")
        (self.folder / ("f"*64 + ".cms")).symlink_to(old)
        before = {f.name for f in self.folder.iterdir()}
        report = review["plan"](self.folder, restored.name)
        self.assertEqual(report.total_bytes, 420)
        self.assertGreaterEqual(len(set(report.keep)), 8)
        self.assertIn(restored.name, report.keep)
        self.assertIn(old.name, report.candidates)
        self.assertTrue(all(p.name in report.keep for p in latest[-7:]))
        self.assertEqual(report.candidate_bytes, sum((self.folder / f).stat().st_size for f in report.candidates))
        self.assertEqual(before, {f.name for f in self.folder.iterdir()})

    def test_one_per_iso_week_and_one_per_day_across_january(self):
        originals = [self.make(i, -i * 7) for i in range(1, 10)]
        extra = [self.make(i+20, -i * 7) for i in range(1, 10)]
        found = list(review["candidates"](self.folder))
        self.assertEqual(set(found), {p.name for p in originals + extra[7:]})
        self.assertEqual(list(review["plan"](self.folder).candidates), found)

    def test_unknown_restore_produces_no_candidate_listing(self):
        self.make(1, -7)
        for ref in ("../fake.cms", "b"*64 + ".cms"):
            got = subprocess.run([sys.executable, "-B", SCRIPT, self.folder, "--protect", ref], capture_output=True)
            self.assertEqual(got.returncode, 2)
            self.assertFalse(got.stdout)

    def test_summary_is_private_and_empty_is_counted(self):
        self.assertIn("0 bytes", review["plan"](self.folder).summary())
        path = self.make(1, 1)
        got = subprocess.run([sys.executable, "-B", SCRIPT, self.folder, "--summary-only", "--protect", path.name],
                             capture_output=True, text=True, check=True)
        self.assertIn("10 bytes", got.stdout)
        self.assertNotIn(path.name, got.stdout)
        self.assertNotIn(str(self.folder), got.stdout)
