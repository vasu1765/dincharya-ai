"""The yearly calendar refresh: what stops it, and the committed record of 2028. Invented rows; no astronomy, no database."""
from datetime import date
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = runpy.run_path(str(ROOT / "scripts/refresh-lunar-calendar.py"), run_name="refresh_test")
RECORD = dict(scope_sha256="s", engine_sha256="e", window=dict(end_exclusive="2028-01-01"))


def bundle(cycle, day, *, held=("amanta-04", "purnimanta-04"), margin=600):
    files = {}
    for rule in TOOL["RULES"]:
        out = rule in held
        row = dict(cycle=cycle, anchor=day, day=None if out else day, status="guarded" if out else "selected", margin_seconds=None if out else margin)
        files[rule + ".profile"] = json.dumps(dict(forecasts=[row])).encode()
        files[rule + ".qualification"] = json.dumps(dict(source_sha256="s", engine_sha256="e")).encode()
    return files


class Checks(unittest.TestCase):
    def record(self, files):
        return TOOL["inventory"](files, RECORD, "2028-01-01", "2029-01-01", {})

    def test_the_record_counts_and_names_the_withheld_dates(self):
        made = self.record(bundle(350, "2028-01-30"))
        self.assertEqual((made["outcomes"], made["withheld"], len(made["files"])), ({"selected": 58, "guarded": 2}, [["2028-01-30", 4, "guarded"]], 120))
        self.assertEqual(TOOL["named"](made["withheld"]), ["2028-01-30  Shukla Chaturthi: it changes within 5 minutes of sunrise"])

    def test_a_guarded_a_missing_or_a_foreign_file_stops_it(self):
        for files in (bundle(350, "2028-01-30", margin=300), bundle(350, "2028-01-30", held=("amanta-04",)),
                      {k: v for k, v in bundle(350, "2028-01-30").items() if k != "amanta-07.profile"},
                      {**bundle(350, "2028-01-30"), "amanta-01.qualification": b'{"source_sha256":"other","engine_sha256":"e"}'}):
            with self.assertRaises(SystemExit):
                self.record(files)

    def test_the_periods_must_join(self):
        TOOL["boundary"](bundle(349, "2027-12-31"), bundle(350, "2028-01-30"))
        for cycle in (349, 351):                    # the same lunar date twice, or one missing
            with self.assertRaises(SystemExit):
                TOOL["boundary"](bundle(349, "2027-12-31"), bundle(cycle, "2028-01-30"))

    def test_the_year_must_follow_the_reviewed_calendar(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            with self.assertRaises(SystemExit):
                TOOL["previous"](2028, root)
            folder = root / "docs/evidence/forecast-2027"
            folder.mkdir(parents=True)
            (folder / "inventory.json").write_text(json.dumps(RECORD))
            self.assertEqual(TOOL["previous"](2028, root), RECORD)
            with self.assertRaises(SystemExit):
                TOOL["previous"](2029, root)


class Record2028(unittest.TestCase):
    def test_the_committed_record(self):
        before, made = (json.loads((ROOT / f"docs/evidence/forecast-{year}/inventory.json").read_bytes()) for year in (2027, 2028))
        self.assertEqual(made["window"], dict(first="2028-01-01", end_exclusive="2029-01-01", previous_end_exclusive=before["window"]["end_exclusive"]))
        for pin in ("scope_sha256", "engine_sha256", "kernel_sha256", "evidence", "rules"):
            self.assertEqual(made[pin], before[pin])
        self.assertEqual(set(made["files"]), set(before["files"]))
        self.assertGreater(made["min_margin_seconds"], 300)
        self.assertEqual(made["outcomes"], {"selected": 684, "skipped": 26, "guarded": 20, "repeated": 14})
        self.assertEqual(2 * len(made["withheld"]), sum(n for name, n in made["outcomes"].items() if name != "selected"))
        self.assertIn(["2028-11-13", 26, "guarded"], made["withheld"])      # Krishna Ekadashi ends at 6:41, at sunrise
        self.assertTrue(all(date(2028, 1, 1) <= date.fromisoformat(day) < date(2029, 1, 1) for day, _, _ in made["withheld"]))

    def test_publisher_and_coverage_use_the_newest_period(self):
        for script, name in (("publish-lunar-inventory", "INVENTORY"), ("lunar-coverage", "INVENTORIES")):
            value = runpy.run_path(str(ROOT / f"scripts/{script}.py"), run_name="refresh_test")[name]
            newest = max((ROOT / "docs/evidence").glob("forecast-*/inventory.json")).relative_to(ROOT).as_posix()
            self.assertEqual(value if isinstance(value, str) else value[-1], newest)


if __name__ == "__main__":
    unittest.main()
