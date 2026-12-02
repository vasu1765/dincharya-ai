"""Offline validation of independent fixture extraction and failure behavior."""
from datetime import date, timedelta
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import hashlib
import html
import json
import os
import re
import tempfile
import unittest

from prototypes.panchang.reference_extraction import (build_fixture, drik_month_html,
    ordinal, pac_rows, read_pinned)


def month_html():
    cells = []
    for day in range(1, 29):
        cells.append(f'<div class="dpHoliday dpMonthGridCell" data-cell-date="{day:02}/02/2026">'
                     f'<span class="dpSunriseTiming"><img alt="Sunrise"><br>07:{day % 60:02}</span>'
                     '<span class="dpCellTithi">Pratipada Shukla</span></div>')
    return ('<h2 class="dpCardTitle dpLeftGridTitle">Monday, February 02, 2026</h2>'
            '<span class="dpElementKey">Amanta Month</span><span class="dpElementValue">Magha</span>'
            '<span class="dpElementKey">Purnimanta Month</span><span class="dpElementValue">Phalguna</span>'
            '<input value="New Delhi, India"><div>Olson Timezone: Asia/Kolkata</div>' + "".join(cells)).encode()


def citation_pattern(label, day):
    stamp = day.strftime("%d %b").lstrip("0")
    return r"(?:" + re.escape(label) + r".{0,300}?" + stamp + r"|" + stamp + r".{0,300}?" + re.escape(label) + r")"


class ExtractionTests(unittest.TestCase):
    def test_complete_grid_and_direct_labels(self):
        result = drik_month_html(month_html(), (2026, 2))
        self.assertEqual(len(result["rows"]), 28)
        self.assertEqual(result["labels"]["purnimanta"], {"month": "phalguna", "intercalation": "ordinary"})
        self.assertEqual(result["rows"][0], ["2026-02-01", 421, 1])

    def test_missing_day_wrong_location_and_unknown_values_reject(self):
        for raw in (month_html().replace(b'data-cell-date="04/02/2026"', b'data-cell-date="04/02/2025"'),
                    month_html().replace(b"New Delhi", b"Elsewhere"),
                    month_html().replace(b"Pratipada Shukla", b"Invented Shukla", 1),
                    month_html().replace(b"Magha", b"Unknown", 1)):
            with self.subTest(raw=raw[:50]), self.assertRaises(ValueError):
                drik_month_html(raw, (2026, 2))
        with self.assertRaises(ValueError):
            ordinal("Invented", "Shukla")

    def test_pac_split_field_and_shuddha_spelling_without_changing_data(self):
        def row(day, month="Shuddha Jyaishtha Sukla", field="S\nunrise"):
            julian = 2440587 + (day - date(1970, 1, 1)).days
            return (f"Julian Day: {julian}.5 {field}: h. 6-05 Sunset: h. 18-00 "
                    f"Tithi: ({month}) Pratipad h. 20-10 Nakshatra: X")
        class Pages:
            pages = [None] * 21 + [type("Page", (), {"extract_text": lambda self: row(date(2026, 6, 16))})()]
        result = pac_rows(Pages(), date(2026, 6, 16), date(2026, 6, 17))
        self.assertEqual(result, [["2026-06-16", 365, 1, "jyeshtha", "ordinary", [[2, 1210]]]])
        class BadPages:
            pages = [None] * 21 + [type("Page", (), {"extract_text": lambda self: row(date(2026, 6, 16), "Invented Month")})()]
        with self.assertRaises(ValueError):
            pac_rows(BadPages(), date(2026, 6, 16), date(2026, 6, 17))
        class BadSunrise:
            pages = [None] * 21 + [type("Page", (), {"extract_text": lambda self:
                row(date(2026, 6, 16)).replace("6-05", "6-75")})()]
        with self.assertRaises(ValueError):
            pac_rows(BadSunrise(), date(2026, 6, 16), date(2026, 6, 17))

    def test_pdf_grid_requires_complete_unambiguous_months(self):
        import calendar
        from prototypes.panchang.reference_extraction import drik_pdf_rows
        def text(month, wrapped=False):
            heading = f"{calendar.month_name[month]} 2027 Pausha - Magha 2083\n"
            days = list(range(1, calendar.monthrange(2027, month)[1] + 1))
            sequence = ([days[-1], 29, 30] + days[:-1]) if month == 1 and wrapped else days
            return heading + "".join(f"07:00\n1\n18:00\n{day}\nPratipada Shukla\n" for day in sequence)
        class Page:
            def __init__(self, value): self.value = value
            def extract_text(self): return self.value
        class Pdf:
            pages = [Page("cover")] + [Page(text(month, wrapped=True)) if part == 0 else Page("festivals")
                                       for month in range(1, 13) for part in range(2)]
        self.assertEqual(len(drik_pdf_rows(Pdf(), 2027)["rows"]), 365)
        class Swapped(Pdf):
            pages = list(Pdf.pages)
            pages[3] = Page(text(1))
        with self.assertRaises(ValueError):
            drik_pdf_rows(Swapped(), 2027)
        class Duplicate(Pdf):
            pages = list(Pdf.pages)
            pages[1] = Page(text(1, wrapped=True) + text(1, wrapped=True))
        with self.assertRaises(ValueError):
            drik_pdf_rows(Duplicate(), 2027)

    def test_incomplete_html_cell_cannot_borrow_adjacent_values(self):
        raw = month_html()
        field = b'<span class="dpCellTithi">Pratipada Shukla</span>'
        head, _, tail = raw.rpartition(field)
        raw = head + tail + (b'<div class="dpInert dpMonthGridCell" data-cell-date="01/03/2026">'
                            b'<span class="dpSunriseTiming"><br>06:00</span>' + field + b'</div>')
        with self.assertRaises(ValueError):
            drik_month_html(raw, (2026, 2))

    def test_digest_and_manifest_corruption_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.html"
            source.write_bytes(month_html())
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            self.assertEqual(read_pinned(source, digest), source.read_bytes())
            with self.assertRaises(ValueError):
                read_pinned(source, "0" * 64)
            manifest = root / "manifest.json"
            entry = {"file": source.name, "sha256": digest, "kind": "drik_delhi_html",
                     "month": [2026, 2], "split": "held_out"}
            manifest.write_text(json.dumps({"schema": "calendar-reference-sources-v1", "sources": [entry]}))
            result = build_fixture(manifest, root)
            self.assertEqual(result["sunrise_guard_seconds"], 300)
            entry["split"] = "unassigned"
            manifest.write_text(json.dumps({"schema": "calendar-reference-sources-v1", "sources": [entry]}))
            with self.assertRaises(ValueError):
                build_fixture(manifest, root)

    @unittest.skipUnless(os.environ.get("DINCHARYA_OC001_PUBLIC_DIR"), "requires explicit public source directory")
    def test_festival_citations_against_original_publication_text(self):
        from pypdf import PdfReader
        root = Path(os.environ["DINCHARYA_OC001_PUBLIC_DIR"])
        evidence = json.loads(Path("prototypes/panchang/festival-reference-evidence.json").read_bytes())
        pac, iskcon = evidence["sources"]
        with ZipFile(BytesIO(read_pinned(root / "EnglishRP2627.zip", pac["sha256"]))) as archive:
            pdf = PdfReader(BytesIO(archive.read("RP 1948 SE Final.pdf")))
            text = " ".join(" ".join(page.extract_text() for page in pdf.pages[5:9]).split())
        for row in evidence["inventory"]:
            if row["source"] != "pac" or row["published"] is None:
                continue
            label = row["festival"].replace("_", " ")
            aliases = {"ram_navami": "Rama Navami", "ganesh_chaturthi": "Ganesha",
                       "vijayadashami": "Vijaya Dasami", "diwali": "Dipavali",
                       "holika_dahan": "Holikadahana", "holi": "Holi",
                       "maha_shivaratri": "Maha Shivaratri", "chaitra_navaratri": "Navaratrambha",
                       "makar_sankranti": "Makara Samkranti", "raksha_bandhan": "Raksha Bandhan",
                       "janmashtami": "Janmashtami(Smarta)"}
            published = row["published"]["smarta"] if isinstance(row["published"], dict) else row["published"]
            day = date.fromisoformat(published)
            self.assertRegex(text, citation_pattern(aliases[row["festival"]], day), row["festival"])
        for case in (row for row in evidence["cases"] if row["source"] == "pac"):
            day = date.fromisoformat(case["day"])
            label = case["festival"].replace("_", " ")
            self.assertRegex(text, citation_pattern(aliases[case["festival"]], day), case["festival"])
        raw = read_pinned(root / "iskcon-2026.html", iskcon["sha256"])
        blocks = raw.decode().split('<div class="dpEventCard ')[1:]
        for case in (row for row in evidence["cases"] if row["source"] == "iskcon"):
            day = date.fromisoformat(case["day"])
            date_text = day.strftime("%B ") + str(day.day) + day.strftime(", %Y")
            matches = [block for block in blocks if case["name"] in block and date_text in block]
            self.assertEqual(len(matches), 1, case["name"])
            text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", matches[0])).split())
            self.assertIn(case["name"], text)
            self.assertIn(date_text, text)
            if "parana" in case:
                self.assertEqual(date.fromisoformat(case["parana"]["day"]), day + timedelta(days=1))
                self.assertIn("Parana - " + case["parana"]["start"] + " to " + case["parana"]["end"], text)

    def test_original_pac_disagreement_remains_unchanged(self):
        data = json.loads(Path("prototypes/panchang/published-calendar-grid.json").read_bytes())
        row = next(row for row in data["editions"][0]["rows"] if row[0] == "2023-12-27")
        previous = next(row for row in data["editions"][0]["rows"] if row[0] == "2023-12-26")
        delhi = next(row for row in data["editions"][2]["rows"] if row[0] == "2023-12-27")
        self.assertEqual(row[:5], ["2023-12-27", 400, 1, "margashirsha", "ordinary"])
        self.assertIn([16, 1803], previous[5])  # Krishna Pratipada begins 30:03 = 06:03 next day.
        self.assertEqual(delhi, ["2023-12-27", "07:12", 16])


if __name__ == "__main__":
    unittest.main()
