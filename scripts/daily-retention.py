"""Print older ciphertext candidates for owner review; retain seven dates and four ISO weeks."""
from datetime import datetime, timezone
from pathlib import Path
import argparse
import re
import stat
from typing import NamedTuple


class Review(NamedTuple):
    keep: tuple
    candidates: tuple
    total_bytes: int
    candidate_bytes: int

    def summary(self):
        return (f"{len(self.keep) + len(self.candidates)} archives · {self.total_bytes} bytes, "
                f"{len(self.keep)} retained · {len(self.candidates)} for review · {self.candidate_bytes} bytes. "
                "Nothing deleted.")


def plan(directory, protect=None):
    """Charge logical bytes once per archive. Protect the verified restore in addition to the calendar windows."""
    files = []
    for path in directory.iterdir():
        if not re.fullmatch(r"[a-f0-9]{64}\.cms", path.name):
            continue
        row = path.lstat()
        if stat.S_ISREG(row.st_mode):
            files.append((row.st_mtime_ns, path.name, row.st_size))
    if protect is not None and not any(name == protect for _, name, _ in files):
        raise ValueError("Use an existing regular archive filename for --protect.")
    days, weeks, kept, older = set(), set(), [], []
    review_bytes = 0
    for stamp, name, size in sorted(files, reverse=True):
        day = datetime.fromtimestamp(stamp // 10**9, timezone.utc).date()
        week = day.isocalendar()[:2]
        daily = day not in days and len(days) < 7
        weekly = week not in weeks and len(weeks) < 4
        if daily:
            days.add(day)
        if weekly:
            weeks.add(week)
        if daily or weekly or name == protect:
            kept.append(name)
        else:
            older.append(name)
            review_bytes += size
    return Review(tuple(kept), tuple(older), sum(row[2] for row in files), review_bytes)


def candidates(directory):
    yield from plan(directory).candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--protect", metavar="RESTORED.cms", help="always retain the named verified restore")
    parser.add_argument("--summary-only", action="store_true", help="show counts and byte totals without filenames")
    args = parser.parse_args()
    try:
        result = plan(args.directory, args.protect)
    except ValueError as exc:
        parser.error(str(exc))
    if args.summary_only:
        print(result.summary())
    else:
        for name in result.candidates:
            print(name)


if __name__ == "__main__":
    main()
