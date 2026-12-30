"""Taking the data out: one read-only read, new private files only, and counts that are compared. Invented rows."""
import copy
import csv
import io
import json
from pathlib import Path
import runpy
import stat
import tempfile
from types import SimpleNamespace
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
T = runpy.run_path(str(ROOT / "scripts/personal-export.py"), run_name="export_test")
RULE = "00000000-0000-4000-8000-000000000001"


def schedule(**changes):
    return dict(dict(schedule=RULE, title="योग, \"long\"", state="active", repeat="weekly", first_day="2027-01-01", time="06:30", minutes=45,
                     reminders_minutes_before=[60, 0], replaces=None, repeat_rule=None, lunar=None), **changes)


def report(**parts):
    parts = {"schedules": [schedule()], "coming-dates": [
        dict(number=7, title="योग, \"long\"", starts="2027-01-01 03:30", ends="2027-01-01 04:15", schedule=RULE)], **parts}
    return {name: dict(count=len(parts.get(name, [])), rows=copy.deepcopy(parts.get(name, []))) for name in T["PARTS"]}


class Export(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / "out"

    def export(self, value, folder=None):
        out = io.StringIO()
        with mock.patch.dict(T["main"].__globals__, read=lambda container: value), redirect_stdout(out):
            return T["main"]([str(folder or self.folder)]), out.getvalue()

    def test_files_are_private_readable_and_counted(self):
        code, out = self.export(report())
        self.assertEqual(code, 0)
        self.assertIn("     1  schedules\n", out)
        self.assertIn("Every count equals the database", out)
        self.assertEqual({p.name for p in self.folder.iterdir()},
                         {f"{n}.{e}" for n in T["PARTS"] for e in ("csv", "json")} | {"coming-dates.ics"})
        self.assertEqual({stat.S_IMODE(p.stat().st_mode) for p in (self.folder, *self.folder.iterdir())}, {0o700, 0o600})
        with open(self.folder / "schedules.csv", encoding="utf-8-sig", newline="") as file:
            row, = csv.DictReader(file)
        self.assertEqual((row["title"], row["repeat"], row["reminders_minutes_before"]), ("योग, \"long\"", "Every Friday", "[60, 0]"))
        self.assertEqual(json.loads((self.folder / "schedules.json").read_text())[0]["minutes"], 45)

    def test_a_different_count_is_told_and_fails(self):
        value = report()
        value["reminders"]["count"] = 2
        code, out = self.export(value)
        self.assertEqual(code, 1)
        self.assertIn("2  reminders  DIFFERENT: 0 in the CSV, 0 in the JSON", out)
        self.assertNotIn("Every count equals", out)

    def test_nothing_is_overwritten_or_put_into_the_public_checkout(self):
        self.folder.mkdir()
        (self.folder / "schedules.csv").write_text("mine")
        for folder in (self.folder, self.folder / "schedules.csv", self.folder / "a/b", ROOT / "export-test"):
            with self.assertRaises(SystemExit):
                self.export(None, folder)
        self.assertEqual([p.read_text() for p in self.folder.iterdir()], ["mine"])
        self.assertFalse((ROOT / "export-test").exists())

    def test_an_unreadable_database_leaves_no_folder(self):
        with mock.patch.object(T["subprocess"], "run", return_value=SimpleNamespace(returncode=1, stdout=b"")):
            with self.assertRaises(SystemExit):
                T["main"]([str(self.folder)])
        self.assertFalse(self.folder.exists())

    def test_one_read_only_transaction_without_secrets(self):
        with mock.patch.object(T["subprocess"], "run", return_value=SimpleNamespace(returncode=0, stdout=b"{}")) as run:
            T["read"]("some-db")
        run.assert_called_once()
        command, sql = run.call_args.args[0], run.call_args.kwargs["input"].decode()
        self.assertEqual((command[3], command[command.index("-U") + 1]), ("some-db", "personal_backup"))
        self.assertTrue(sql.startswith("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;") and sql.endswith("ROLLBACK;\n"))
        self.assertEqual(sql.count(";"), 5)
        for private in ("recipient", "bot", "chat", "message", "sha256", "lease", "journal", "request"):
            self.assertNotIn(private, sql.replace("n.message IS NULL", ""))        # whether it arrived, never its number

    def test_export_local_cards_and_ratings_without_chat_identifiers(self):
        cards = [{"card": RULE, "question": "Which case?", "answer": "द्वितीया २"}]
        tries = [{"attempt": RULE, "card": RULE, "revealed": True, "rating": "again"}]
        rows = {"learning-cards": cards, "learning-card-attempts": tries}
        self.assertEqual(self.export(report(**rows))[0], 0)
        for name, values in rows.items():
            self.assertEqual(json.loads((self.folder / (name + ".json")).read_text(encoding="utf-8")), values)
            self.assertIn(name, T["PARTS"])
        self.assertIn("c.answer", T["PARTS"]["learning-cards"][0])
        self.assertIn("a.rating", T["PARTS"]["learning-card-attempts"][0])

    def test_bills_keep_the_final_moved_date_and_exact_paise(self):
        sql = T["PARTS"]["bill-payments"][0]
        self.assertIn("e.original=x.occurrence", sql)
        self.assertIn("n.source=e.replacement", sql)
        self.assertIn("amount_paise::numeric / 100", sql)
        self.assertIn("removed_at IS NULL", sql)
        self.assertIn("bill-schedules", T["PARTS"])

    def test_repeats_in_words(self):
        def words(**changes):
            return T["repeat"](schedule(**changes))
        month = dict(version=1, anchor="2027-01-31", unit="month", interval=1, weekdays=[], month_days=[], ordinal_weekdays=[],
                     last_day=True, invalid_date=None, until=None, count=None)
        self.assertEqual(words(repeat="yearly", first_day="2027-07-05"), "Every year on 5 Jul")
        self.assertEqual(words(repeat="gregorian", repeat_rule=month), "Every month on the last day")
        lunar = dict(frequency="monthly", month=None, convention="amanta", ordinals=[11])
        self.assertEqual(words(lunar=lunar), "Every month on Shukla Ekadashi (Amanta months)")
        self.assertEqual(words(lunar=dict(lunar, ordinals=[11, 26])), "Every month on Ekadashi in both Pakshas (Amanta months)")

    def test_the_lunar_choices_are_in_both_files(self):
        lunar = dict(frequency="monthly", month=None, convention="amanta", ordinals=[25], months="ordinary", repeated="review", basis="sunrise")
        code, _ = self.export(report(schedules=[schedule(repeat="once", lunar=lunar), schedule()]))
        self.assertEqual(code, 0)
        rows = json.loads((self.folder / "schedules.json").read_text())
        with open(self.folder / "schedules.csv", encoding="utf-8-sig", newline="") as file:
            sheet = list(csv.DictReader(file))
        self.assertEqual((rows[0]["repeat"], rows[0]["lunar"]), ("Every month on Krishna Dashami (Amanta months)", dict(lunar, paksha="krishna")))
        self.assertEqual(json.loads(sheet[0]["lunar"]), rows[0]["lunar"])
        self.assertEqual((rows[1]["lunar"], sheet[1]["lunar"]), (None, ""))

    def test_the_calendar_has_one_utc_event_a_date_in_short_lines(self):
        text = T["calendar"]([dict(number=7, title="पूजा; a, b " * 9, starts="2027-01-01 03:30", ends=None, schedule=RULE)])
        self.assertTrue(all(len(line.encode()) <= 75 for line in text.split("\r\n")))
        whole = text.replace("\r\n ", "")
        self.assertIn("DTSTART:20261231T220000Z\r\n", whole)
        self.assertIn("SUMMARY:पूजा\\; a\\, b ", whole)
        self.assertNotIn("DTEND", whole)


if __name__ == "__main__":
    unittest.main()
