"""Static helpers for reading the unexecuted unified migrations (no database, no execution)."""
from hashlib import sha256
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "database" / "experimental" / "unified"
LOCK = "pg_advisory_xact_lock(18890421)"
_FUNCTION = re.compile(r"CREATE (?:OR REPLACE )?FUNCTION\s+([\w.]+)\((.*?)\bAS \$\$(.*?)\$\$", re.S)
_WRITE = re.compile(r"\b(FOR UPDATE|FOR SHARE|INSERT INTO|UPDATE beta|DELETE FROM|PERFORM beta\.materialize_candidate)")


def read(name):
    return (MIGRATIONS / name).read_text()


def functions(name):
    """{qualified name: (header, body)} for every function a migration creates."""
    return {m.group(1): (m.group(2), m.group(3)) for m in _FUNCTION.finditer(read(name))}


def lock_precedes_writes(body):
    """True when the writer lock is taken before any row lock or write in the body."""
    lock = body.find(LOCK)
    first = _WRITE.search(body)
    return lock >= 0 and (first is None or lock < first.start())


def manifest():
    """Parse MANIFEST.sha256 into {file: digest}."""
    rows = {}
    for line in (MIGRATIONS / "MANIFEST.sha256").read_text().splitlines():
        digest, file = line.split()
        rows[file] = digest
    return rows


def digest(name):
    return sha256((MIGRATIONS / name).read_bytes()).hexdigest()
