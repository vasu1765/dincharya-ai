"""Disposable source archive inputs and publication checks."""
import json
import os
from pathlib import Path
import re

from . import target

SEED = "tools/uat/isolated/fixtures/worker-source.sql"
# Include conditional migration backfills even when they insert zero rows on a fresh chain.
MIGRATION_SEEDED = (
    "beta.lunar_profile_scope", "beta.lunar_reference", "beta.lunar_rule_member",
    "beta.monthly_dashami_calendar", "beta.pre_activation_key_fence",
)
TOC_ENTRY = re.compile(r"[0-9]+; [0-9]+ [0-9]+ (TABLE DATA|SEQUENCE SET) beta ([a-z0-9_]+) personal_executor")
BASELINE_NAME = "cutover-baseline.json"
TOC_NAME = "archive-toc.txt"


def verify_baseline(raw, system_identifier):
    from . import environment

    baseline = json.loads(raw)
    target.refuse(not isinstance(baseline, dict) or set(baseline) != {
        "database", "database_oid", "system", "epoch", "owner", "bot", "prior_digest", "cursor", "history_sha256"
    }, "invalid worker source baseline fields")
    target.refuse(baseline["database"] != target.DB_NAME or baseline["system"] != system_identifier
                  or baseline["epoch"] != "8aac5f5b-b9e1-4bdd-af63-95d80e3656cf"
                  or type(baseline["owner"]) is not int or baseline["owner"] != target.SYNTHETIC_OWNER
                  or type(baseline["bot"]) is not int or baseline["bot"] != target.SYNTHETIC_BOT
                  or type(baseline["cursor"]) is not int or baseline["cursor"] != 0
                  or baseline["prior_digest"] != environment.sha256(b"UAT worker source legacy daily release")
                  or not re.fullmatch(r"[1-9][0-9]*", baseline["database_oid"])
                  or not re.fullmatch(r"[0-9a-f]{64}", baseline["history_sha256"]),
                  "worker source baseline differs from the disposable fixture")
    return baseline


def verify_toc(raw):
    entries = set()
    for line in raw.splitlines():
        if not line.strip() or line.startswith(";"):
            continue
        entry = TOC_ENTRY.fullmatch(line)
        target.refuse(entry is None or entry.groups() in entries, "unexpected worker archive TOC entry")
        entries.add(entry.groups())
    tables = {f"beta.{name}" for kind, name in entries if kind == "TABLE DATA"}
    target.refuse(bool(tables.intersection(MIGRATION_SEEDED)) or not {
        "beta.authority", "beta.live_release", "beta.proposal", "beta.occurrence", "beta.slot"
    } <= tables or not {("SEQUENCE SET", "occurrence_id_seq"), ("SEQUENCE SET", "slot_id_seq")} <= entries,
        "worker archive TOC does not match the seed and exclusions")


def outside_git(path, repo):
    resolved = Path(path).resolve()
    return not target.inside(resolved, repo) and not any(
        (root / ".git").is_file() or (root / ".git" / "HEAD").is_file()
        or ((root / "HEAD").is_file() and (root / "objects").is_dir())
        for root in (resolved, *resolved.parents))


def check_output(path, repo):
    from . import environment

    target.refuse(path is None or not target.SAFE_PATH.fullmatch(str(path))
                  or target.path_forbidden(path) or not outside_git(path, repo),
                  "worker source output requires a private absolute directory outside Git")
    with environment.directory(path) as fd:
        check_empty(fd)


def check_empty(fd):
    from . import environment

    environment._private(fd)
    target.refuse(os.fstat(fd).st_mode & 0o777 != 0o700 or bool(os.listdir(fd)),
                  "worker source output directory must be empty with mode 0700")


def publish(path, files):
    from . import environment

    with environment.directory(path) as fd:
        check_empty(fd)
        written = []
        try:
            for name, content in files.items():
                file = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
                written.append(name)
                with os.fdopen(file, "wb") as handle:
                    handle.write(content)
                    handle.flush()
                    os.fsync(handle.fileno())
            os.fsync(fd)
        except (OSError, KeyboardInterrupt):
            for name in written:
                os.unlink(name, dir_fd=fd)
            raise
