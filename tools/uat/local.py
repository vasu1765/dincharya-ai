"""Private local storage and reports. No provider or upload integration."""
from collections import Counter
from contextlib import contextmanager
import csv
import fcntl
import io
import json
import os
from pathlib import Path
import stat
from statistics import median
import tempfile

from .model import Refused

PRIVATE = Path.home() / ".dincharya-uat"


def directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise Refused("Local state directory must be real, owner-held and mode 0700")
    return path


def fd_private(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
        os.close(fd)
        raise Refused("Local file must be owner-held, alone and mode 0600")
    return fd


def read_private(path):
    with os.fdopen(fd_private(path, os.O_RDONLY), "rb") as stream:
        value = stream.read(256_001)
    if len(value) > 256_000:
        raise Refused("Local input exceeds its size limit")
    return value


@contextmanager
def single_runner(root):
    with os.fdopen(fd_private(root / "runner.lock", os.O_RDWR | os.O_CREAT), "r+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused("Another UAT operation is active") from None
        yield


def write_private(path, text):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def report(root, data):
    rows = data["results"]
    counts = dict(Counter(row["state"] for row in rows))
    latencies = [step["seconds"] for row in rows for step in row["steps"] if "seconds" in step]
    steps = Counter(row["category"] for row in rows if row["state"] != "NOT TESTED")
    findings = []
    seen = set()
    for row in rows:
        if row["state"] in ("PASS", "NOT TESTED"):
            continue
        refs = sorted(set(row["refs"]))
        key = (row["state"], tuple(refs) or (row["id"],))
        if key in seen:
            continue
        seen.add(key)
        finding = {"case": row["id"], "category": row["category"], "disposition": row["state"],
                   "existing_feedback_ids": refs, "severity": "high" if row["state"] == "SAFETY ISSUE" else "review",
                   "expected": [step["expected"] for step in row["steps"]],
                   "observed": [step["observed"] for step in row["steps"]],
                   "evidence": row.get("reason", "Review recorded structural evidence"),
                   "reproduction": [step["action"] for step in row["steps"]],
                   "cause_hypothesis": "Unassigned pending reproduction",
                   "suggestion": "Review against the linked feedback and accepted source",
                   "regression": "Add a deterministic fixture if a defect is reproducible"}
        findings.append(finding)
    payload = {**data, "coverage": {"dispositions": counts, "by_category_executed": dict(steps)},
               "latency_seconds": {"samples": len(latencies), "median": median(latencies) if latencies else None,
                                   "max": max(latencies, default=None)}, "findings": findings}
    write_private(root / "results.json", json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    write_private(root / "findings.json", json.dumps(findings, indent=2, ensure_ascii=False) + "\n")
    csv_file = io.StringIO()
    csv_rows = csv.writer(csv_file)
    csv_rows.writerow(("case", "category", "classification", "turns"))
    for row in rows:
        csv_rows.writerow((row["id"], row["category"], row["state"], len(row["steps"])))
    write_private(root / "summary.csv", csv_file.getvalue())
    lines = ["# Telegram UAT", "", f"Evidence type: {data['transport']}", "",
             "| Case | Classification | Captured turns |", "| --- | --- | ---: |"]
    lines.extend(f"| {row['id']} | {row['state']} | {len(row['steps'])} |" for row in rows)
    excerpts = [(row["id"], step) for row in rows for step in row["steps"] if "sanitized_text" in step]
    if excerpts:
        lines.extend(["", "## Sanitized response evidence", ""])
        for case_id, step in excerpts:
            lines.append(f"- {case_id} · {step['attribution']}")
            lines.extend(f"  > {line}" for line in step["sanitized_text"].splitlines())
    lines.extend(["", f"Coverage: {counts}", f"Latency: {payload['latency_seconds']}",
                  f"Cleanup: {data['cleanup']}", "", "## Findings", ""])
    lines.extend(f"- {item['case']} · {item['disposition']} · "
                 f"{', '.join(item['existing_feedback_ids']) or 'unmapped'} · {item['evidence']}" for item in findings)
    write_private(root / "report.md", "\n".join(lines) + "\n")
