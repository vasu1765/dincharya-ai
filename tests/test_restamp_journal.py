"""scripts/restamp-journal.py on synthetic journals: the exact WSL fault, its repair, and every refusal."""
import json
from pathlib import Path
import runpy
import shutil
import tempfile
import unittest
from unittest import mock

from dincharya import segmented_journal as sj
from dincharya.authority_journal import AuthenticationError, _atomic_write, canonical

TOOL = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/restamp-journal.py"), run_name="restamp_test")
KEY = b"k" * 32


class Stop(RuntimeError):
    pass


class Restamp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        self.journal, self.tip, self.copy = base / "authority", base / "tip", base / "copy"
        self.tip.mkdir(mode=0o700)
        sj.SegmentedJournal.create(self.journal, KEY).close()
        self.head = sj._read_manifest(self.journal, KEY)[0]["head"]
        _atomic_write(self.tip, "head.json", canonical(self.head))
        self.said = []

    def move(self, field=0):
        """Re-sign the manifest as if it had been written while the disk had another device number (or inode)."""
        manifest, _ = sj._read_manifest(self.journal, KEY)
        for stamp in [entry["stamp"] for entry in manifest["segments"]] + [manifest["index_stamp"]]:
            stamp[field] += 32
        sj._write_manifest(self.journal, KEY, manifest)

    def run_tool(self, key=KEY, confirm=None):
        return TOOL["restamp"](self.journal, self.tip, key, self.copy, sj, Stop, confirm or self.said.append)

    def scrub(self):
        sj.SegmentedJournal.scrub(self.journal, KEY, trusted_head=self.head)

    def test_the_device_change_is_refused_by_scrub_and_repaired_without_touching_history(self):
        self.move()
        before = TOOL["digests"](self.journal)
        with self.assertRaisesRegex(AuthenticationError, "changed since verification"):
            self.scrub()
        self.assertIn("unchanged", self.run_tool())
        self.assertIn("Device number", self.said[0])
        self.scrub()
        sj.SegmentedJournal.open(self.journal, KEY, trusted_head=self.head).close()
        self.assertEqual(TOOL["digests"](self.journal), before)
        self.assertEqual(json.loads((self.tip / "head.json").read_bytes()), self.head)
        self.assertIn("nothing was changed", self.run_tool())

    def test_every_other_difference_is_refused_before_any_write(self):
        self.move()
        with self.assertRaises(AuthenticationError):
            self.run_tool(key=b"x" * 32)
        _atomic_write(self.tip, "head.json", canonical(dict(self.head, sequence=9)))
        with self.assertRaisesRegex(Stop, "trusted tip"):
            self.run_tool()
        _atomic_write(self.tip, "head.json", canonical(self.head))
        self.move(field=1)
        with self.assertRaisesRegex(Stop, "more than the device number"):
            self.run_tool()
        self.assertFalse(self.copy.exists())

    def test_a_declined_or_interrupted_run_can_be_repeated(self):
        self.move()
        manifest = (self.journal / sj.MANIFEST).read_bytes()
        with self.assertRaises(Stop):
            self.run_tool(confirm=mock.Mock(side_effect=Stop("declined")))
        self.assertEqual((self.journal / sj.MANIFEST).read_bytes(), manifest)
        with mock.patch.object(sj, "_write_manifest", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_tool()                 # the cache was replaced, the manifest was not
        self.run_tool()
        self.scrub()

    def test_a_journal_that_differs_from_the_private_copy_is_refused(self):
        self.move()
        shutil.copytree(self.journal, self.copy / "authority")
        shutil.copytree(self.tip, self.copy / "tip")
        (self.copy / "authority" / sj._segment_name(0)).write_bytes(b"other")
        with self.assertRaisesRegex(Stop, "private copy"):
            self.run_tool()


if __name__ == "__main__":
    unittest.main()
