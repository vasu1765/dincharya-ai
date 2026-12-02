"""Strict, offline extraction of factual public calendar references.

The expected values come only from pinned publications.  This module contains
no astronomy calculation and never changes an unparsed value to make it agree.
"""
from datetime import date, datetime, timedelta
from io import BytesIO
import calendar
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile


MONTHS = dict(zip(
    ("Chaitra", "Vaisakha", "Jyaishtha", "Ashadha", "Sravana", "Bhadra", "Asvina",
     "Kartika", "Margasirsa", "Pausha", "Magha", "Phalguna"),
    ("chaitra", "vaishakha", "jyeshtha", "ashadha", "shravana", "bhadrapada",
     "ashvina", "kartika", "margashirsha", "pausha", "magha", "phalguna"), strict=True))
DRIK_MONTHS = dict(zip(
    ("Chaitra", "Vaishakha", "Jyeshtha", "Ashadha", "Shravana", "Bhadrapada",
     "Ashwina", "Kartika", "Margashirsha", "Pausha", "Magha", "Phalguna"),
    ("chaitra", "vaishakha", "jyeshtha", "ashadha", "shravana", "bhadrapada",
     "ashvina", "kartika", "margashirsha", "pausha", "magha", "phalguna"), strict=True))
TITHIS = dict(zip(
    ("Pratipad", "Dvitiya", "Tritiya", "Chaturthi", "Panchami", "Shashthi", "Saptami",
     "Ashtami", "Navami", "Dasami", "Ekadasi", "Dvadasi", "Trayodasi", "Chaturdasi", "Purnima"),
    range(1, 16), strict=True))
TITHIS.update(Chaturti=4, Shasthi=6, Amavasya=15, Pratipada=1, Dwitiya=2, Dashami=10,
              Ekadashi=11, Dwadashi=12, Trayodashi=13, Chaturdashi=14)

JULIAN = re.compile(r"Julian\s*Day:\s*(\d+)\.5")
PAC_ROW = re.compile(r"Sunrise:\s*h\.\s*(\d+)-(\d+)\s+Sunset:.*?Tithi\s*:\s*\(([^)]+)\)\s*(.*?)Nakshatra", re.S)
PAC_EDGE = re.compile(r"([A-Za-z]+)\s+h\.\s*(\d+)-(\d+)")
DRIK_PDF_ROW = re.compile(
    r"(?m)^(\d\d:\d\d)\n(\d{1,2}(?:,\s*\d{1,2})?)\n(\d\d:\d\d)\n(\d{1,2})\n"
    r"([A-Za-z]+) (Shukla|Krishna)\s*$")
DRIK_CELL_START = re.compile(
    r'<div class="[^"]*dpMonthGridCell"[^>]*data-cell-date="(\d\d/\d\d/\d{4})">')
DRIK_SUNRISE = re.compile(r'<span class="dpSunriseTiming">.*?<br>(\d\d):(\d\d)</span>', re.S)
DRIK_TITHI = re.compile(r'<span class="dpCellTithi">([A-Za-z]+) (Shukla|Krishna)</span>')


def read_pinned(path, expected):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("public source must be a regular non-symlink file")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("public source digest mismatch")
    return raw


def ordinal(label, paksha):
    try:
        return TITHIS[label] + (15 if paksha == "Krishna" else 0)
    except KeyError as exc:
        raise ValueError("unknown published Tithi label") from exc


def pac_rows(pdf, first, last):
    """Extract the publisher's Central Station labels and rounded endpoints."""
    rows = {}
    for page in pdf.pages[21:122]:
        # pypdf 6.1.1 splits this one word in the 1948 edition.  Restrict the
        # layout repair to the field name; never repair published calendar data.
        text = page.extract_text().replace("S\nunrise:", "Sunrise:")
        markers = list(JULIAN.finditer(text))
        for i, marker in enumerate(markers):
            day = date(1970, 1, 1) + timedelta(days=int(marker[1]) - 2440587)
            if not first <= day < last:
                continue
            content = text[marker.end():markers[i + 1].start() if i + 1 < len(markers) else len(text)]
            match = PAC_ROW.search(content)
            if not match:
                raise ValueError(f"unparsed PAC daily row: {day}")
            *kind, name, paksha = match[3].split()
            if kind not in ([], ["Mala"], ["Suddha"], ["Shuddha"]) or paksha not in ("Sukla", "Krishna"):
                raise ValueError(f"unknown PAC month label: {day}")
            try:
                month = MONTHS[name]
            except KeyError as exc:
                raise ValueError(f"unknown PAC month: {day}") from exc
            period = match[4].split("then")
            current = ordinal(period[0].split()[0], paksha)
            edges = []
            for j, segment in enumerate(period):
                boundary = PAC_EDGE.search(segment)
                if not boundary:
                    if len(period) != 1 or "ahoratra" not in segment:
                        raise ValueError(f"unparsed PAC transition: {day}")
                    continue
                ending = (current - 1 + j) % 30 + 1
                if TITHIS.get(boundary[1]) != (ending - 1) % 15 + 1:
                    raise ValueError(f"inconsistent PAC transition: {day}")
                hour, minute = map(int, boundary.groups()[1:])
                if not (0 <= minute < 60 and 0 <= hour < 31):
                    raise ValueError(f"invalid PAC transition time: {day}")
                edges.append([ending % 30 + 1, hour * 60 + minute])
            sunrise_hour, sunrise_minute = int(match[1]), int(match[2])
            if not (0 <= sunrise_hour < 24 and 0 <= sunrise_minute < 60):
                raise ValueError(f"invalid PAC sunrise time: {day}")
            if day in rows:
                raise ValueError("duplicate PAC day")
            rows[day] = [day.isoformat(), sunrise_hour * 60 + sunrise_minute, current, month,
                         "adhika" if kind == ["Mala"] else "ordinary", edges]
    expected = [first + timedelta(days=i) for i in range((last - first).days)]
    if sorted(rows) != expected:
        raise ValueError("PAC daily coverage has gaps or duplicates")
    return [rows[d] for d in expected]


def drik_pdf_rows(pdf, year):
    """Extract the 2027 Delhi PDF grid; retain the publisher's daily labels."""
    rows = []
    displayed = []
    for month in range(1, 13):
        page = pdf.pages[month * 2 - 1]
        text = page.extract_text()
        heading = re.match(r"([A-Za-z]+) " + str(year) + r" ([A-Za-z]+)(?: \d+)? - ([A-Za-z]+)(?: \d+)?\n", text)
        if not heading or heading[1] != calendar.month_name[month]:
            raise ValueError("unexpected Drik PDF month heading")
        try:
            names = [_drik_month(heading[2])[0], _drik_month(heading[3])[0]]
        except ValueError as exc:
            raise ValueError("unknown Drik PDF month heading") from exc
        displayed.append(names)
        readings = []
        for match in DRIK_PDF_ROW.finditer(text):
            readings.append((int(match[4]), match[1], ordinal(match[5], match[6])))
        if text.count(heading.group(0)) != 1:
            raise ValueError(f"duplicate Delhi PDF month heading: month={month}")
        expected = list(range(1, calendar.monthrange(year, month)[1] + 1))
        groups = [readings[i:i + len(expected)] for i in range(len(readings))
                  if [r[0] for r in readings[i:i + len(expected)]] == expected]
        if not groups:
            for wrapped in (1, 2):
                if [r[0] for r in readings[:wrapped]] != expected[-wrapped:]:
                    continue
                for i in range(wrapped, len(readings)):
                    portion = readings[i:i + len(expected) - wrapped]
                    if [r[0] for r in portion] == expected[:-wrapped]:
                        groups.append(portion + readings[:wrapped])
        if len(groups) != 1:
            raise ValueError(f"unresolved Delhi PDF day-grid layout: month={month}")
        for day, dawn, number in groups[0]:
            hour, minute = map(int, dawn.split(":"))
            rows.append([date(year, month, day).isoformat(), hour * 60 + minute, number])
    return {"rows": rows, "displayed_purnimanta_months": displayed}


def _drik_month(label):
    match = re.fullmatch(r"([A-Za-z]+)(?: \(Adhik\))?", label)
    if not match or match[1] not in DRIK_MONTHS:
        raise ValueError("unknown Drik month label")
    return DRIK_MONTHS[match[1]], "adhika" if "(Adhik)" in label else "ordinary"


def drik_month_html(raw, expected_month):
    """Read one public month grid plus its independent selected-day labels."""
    text = raw.decode("utf-8")
    title = re.search(r'<h2 class="dpCardTitle dpLeftGridTitle">([A-Za-z]+), ([A-Za-z]+) (\d+), (\d+)</h2>', text)
    if not title:
        raise ValueError("missing Drik selected-day identity")
    selected = datetime.strptime(" ".join(title.groups()[1:]), "%B %d %Y").date()
    if (selected.year, selected.month) != expected_month:
        raise ValueError("Drik response is for the wrong month")
    labels = {}
    for convention, field in (("amanta", "Amanta Month"), ("purnimanta", "Purnimanta Month")):
        match = re.search(r'dpElementKey">' + field + r'</span><span class="dpElementValue">([^<]+)</span>', text)
        if not match:
            raise ValueError("missing direct Drik month label")
        month, kind = _drik_month(match[1])
        labels[convention] = {"month": month, "intercalation": kind}
    location = re.search(r'value="New Delhi, India"', text)
    if not location or "Olson Timezone: Asia/Kolkata" not in text:
        raise ValueError("Drik location or timezone mismatch")
    rows = {}
    cells = list(DRIK_CELL_START.finditer(text))
    for index, start in enumerate(cells):
        opening = start.group(0)
        if "dpInert" in opening:
            continue
        cell = text[start.end():cells[index + 1].start() if index + 1 < len(cells) else len(text)]
        sunrise = DRIK_SUNRISE.search(cell)
        tithi = DRIK_TITHI.search(cell)
        if not sunrise or not tithi:
            raise ValueError("incomplete Drik grid cell; adjacent cells cannot supply fields")
        day = datetime.strptime(start[1], "%d/%m/%Y").date()
        if (day.year, day.month) != expected_month or day in rows:
            raise ValueError("unexpected or duplicate Drik grid date")
        hour, minute = int(sunrise[1]), int(sunrise[2])
        if hour > 23 or minute > 59:
            raise ValueError("invalid Drik sunrise")
        rows[day] = [day.isoformat(), hour * 60 + minute, ordinal(tithi[1], tithi[2])]
    count = calendar.monthrange(*expected_month)[1]
    expected = [date(*expected_month, n) for n in range(1, count + 1)]
    if sorted(rows) != expected:
        raise ValueError("Drik daily coverage has gaps or duplicates")
    return {"selected_day": selected.isoformat(), "labels": labels,
            "rows": [rows[d] for d in expected]}


def extract(source, public_dir):
    """Extract one manifest entry after authenticating its pinned byte digest."""
    if Path(source["file"]).name != source["file"]:
        raise ValueError("public source file must be a basename in the explicit public directory")
    raw = read_pinned(Path(public_dir) / source["file"], source["sha256"])
    if source["kind"] == "pac_central":
        from pypdf import PdfReader  # Only PDF extraction needs the pinned dependency.
        with ZipFile(BytesIO(raw)) as archive:
            if archive.namelist() != [source["pdf_member"]]:
                raise ValueError("unexpected PAC archive contents")
            pdf = PdfReader(BytesIO(archive.read(source["pdf_member"])))
        first, last = date.fromisoformat(source["first"]), date.fromisoformat(source["end"])
        return {"first": source["first"], "end": source["end"],
                "rows": pac_rows(pdf, first, last)}
    if source["kind"] == "drik_delhi_pdf":
        from pypdf import PdfReader
        pdf = PdfReader(BytesIO(raw))
        if len(pdf.pages) != 25 or "Delhi" not in pdf.pages[0].extract_text():
            raise ValueError("unexpected Drik PDF edition")
        return drik_pdf_rows(pdf, source["year"])
    if source["kind"] == "drik_delhi_html":
        result = drik_month_html(raw, tuple(source["month"]))
        if source.get("selected_day_only"):
            result["rows"] = [row for row in result["rows"] if row[0] == result["selected_day"]]
        return result
    raise ValueError("unsupported public source kind")


def build_fixture(manifest_path, public_dir):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    if manifest.get("schema") != "calendar-reference-sources-v1":
        raise ValueError("unsupported reference manifest")
    sources = []
    for source in manifest["sources"]:
        if source.get("split") not in ("calibration", "held_out"):
            raise ValueError("each edition needs an explicit evidence split")
        # Copy provenance only; do not let downloaded bytes specify authority.
        edition = {key: value for key, value in source.items() if key not in ("file", "pdf_member", "month", "year")}
        edition["extraction_method"] = (
            "pypdf 6.1.1 strict Julian-day and PAC daily-row grammar; published rounded values preserved"
            if source["kind"] == "pac_central" else
            "stdlib strict Drik grid/selected-day HTML fields; inert adjacent-month cells rejected"
            if source["kind"] == "drik_delhi_html" else
            "pypdf 6.1.1 strict Drik Delhi PDF daily-grid extraction; wrapped weeks resolved by civil date")
        edition["extraction"] = extract(source, public_dir)
        sources.append(edition)
    return {"schema": "independent-calendar-references-v1", "time_zone": "Asia/Kolkata",
            "location": {"city": "New Delhi", "latitude": "28 38 08 N", "longitude": "77 13 28 E"},
            "publisher_timing_diagnostic_seconds": 90, "sunrise_guard_seconds": 300,
            "source_policy": {"primary": "Drik Panchang, Delhi", "secondary": "IMD Positional Astronomy Centre"},
            "licensing": "Public factual fields only; publications remain external. No blanket redistribution permission inferred.",
            "sources": sources}


def write_fixture(manifest_path, public_dir, output):
    data = build_fixture(manifest_path, public_dir)
    Path(output).write_text(json.dumps(data, ensure_ascii=True, separators=(",", ":")) + "\n", encoding="utf-8")
