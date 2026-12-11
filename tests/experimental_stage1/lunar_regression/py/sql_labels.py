"""Offline helper: extracts the PASS labels and expected SQLSTATE rejections from the native SQL files, renders the
generated header block, and (when run as a script) rewrites the headers and sql/EXPECTED_LABELS.txt.
It never connects to a database and never executes SQL.

    PYTHONPATH=.:tests python -B -m tests.experimental_stage1.lunar_regression.py.sql_labels --write
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SQL = ROOT / "sql"
RUNNER = ROOT / "run_lunar_regression.sql"
BEGIN = "-- @@BEGIN-GENERATED-HEADER"
END = "-- @@END-GENERATED-HEADER"
FINAL_LABEL = "S99-all-scenarios-completed"

CHK = re.compile(r"t_lr\.chk\(\s*'([^']+)'")
SQLSTATE = re.compile(r"t_lr\.chk_sqlstate\(\s*'([^']+)'\s*,\s*'([^']+)'")
EXPECT = re.compile(r"t_lr\.expect\(\s*'([^']+)'\s*,\s*'[^']+'\s*,\s*'([^']+)'")
EXPECT_VAL = re.compile(r"t_lr\.expect_val\(\s*'([^']+)'")


def sql_files():
    return sorted(SQL.glob("[0-9][0-9]_*.sql"))


def code_of(path):
    return "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("--"))


def scan(path):
    """Returns (ordered labels, {label: sqlstate} for expected rejections)."""
    text = code_of(path)
    found = []
    rejections = {}
    for rx in (CHK, SQLSTATE, EXPECT, EXPECT_VAL):
        for m in rx.finditer(text):
            found.append((m.start(), m.group(1)))
            if rx in (SQLSTATE, EXPECT) and m.group(2) != "none":
                rejections[m.group(1)] = m.group(2)
    found.sort()
    return [label for _, label in found], rejections


def render_header(labels, rejections):
    lines = [BEGIN, "-- EXPECTED LABELS (%d):" % len(labels)]
    lines += ["--   " + label for label in labels]
    if rejections:
        lines.append("-- EXPECTED REJECTIONS (label -> SQLSTATE):")
        lines += ["--   %s -> %s" % (label, rejections[label]) for label in labels if label in rejections]
    else:
        lines.append("-- EXPECTED REJECTIONS (label -> SQLSTATE): none")
    lines.append(END)
    return "\n".join(lines)


def header_of(path):
    text = path.read_text()
    a, b = text.find(BEGIN), text.find(END)
    return None if a < 0 or b < 0 else text[a:b + len(END)]


def expected_all():
    labels = []
    for path in sql_files():
        labels += scan(path)[0]
    return labels + [FINAL_LABEL]


def write():
    for path in sql_files():
        labels, rejections = scan(path)
        text = path.read_text()
        a, b = text.find(BEGIN), text.find(END)
        path.write_text(text[:a] + render_header(labels, rejections) + text[b + len(END):])
    (SQL / "EXPECTED_LABELS.txt").write_text("\n".join(expected_all()) + "\n")


if __name__ == "__main__":
    if "--write" in sys.argv:
        write()
    print(len(expected_all()), "labels")
