#!/usr/bin/env python3
"""Regenerate docs/daily-release.sha256 from the checked-out final release candidate.

Deterministic and offline. Every existing entry keeps its position and its hash is recomputed. Appended in sorted
order:
- the runtime import closure of the existing entries plus the daily entry points, which includes the conflict
  override modules;
- the 53 ordered release migrations and the later Gregorian, lunar and learning packages (each verified
  against its pin), with the associated pin files;
- the M2 completion regression and forecast evidence.

Run only on a clean tree at the final commit. Pass --check to verify the recorded file without writing.
"""
import ast
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "docs/daily-release.sha256"
ENTRY_POINTS = ("dincharya/daily_live.py", "dincharya/daily_launcher.py", "dincharya/api/app.py")
SERVICE = ("scripts/personal-api.py", "scripts/qr.py", "ops/api-compose.yaml", "ops/api-requirements.txt")        # the app's service
PINS = "database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt"
UNIFIED = "database/experimental/unified/MANIFEST.sha256"
SUFFIX = {
    "database/experimental/gregorian/MANIFEST.sha256": ["e0036_00_gregorian_recurrence.sql", "e0036_01_occurrence_exceptions.sql"],
    "database/experimental/panchang/MANIFEST.sha256": ["e0037_00_lunar_profile_windows.sql"],
    "database/experimental/adhyayan/MANIFEST.sha256": ["e0038_00_learning.sql", "e0038_01_preferences.sql", "e0038_02_approval_length.sql"],
    "database/experimental/m4/MANIFEST.sha256": ["e0039_00_cancel_paused.sql", "e0039_01_lunar_continuity.sql", "e0039_02_skip_plain_rules.sql",
                                                 "e0039_03_single_dates.sql"],
    "database/experimental/m5/MANIFEST.sha256": ["e0040_00_daily_companion.sql"],
    "database/experimental/m6/MANIFEST.sha256": ["e0041_00_reliability.sql"],
    "database/experimental/m7/MANIFEST.sha256": ["e0042_00_arogya.sql"],
    "database/experimental/m8/MANIFEST.sha256": ["e0043_00_vittiya.sql"],
    "database/experimental/m9/MANIFEST.sha256": ["e0044_00_chintan.sql"],
    "database/experimental/m10/MANIFEST.sha256": ["e0045_00_cards.sql", "e0045_01_reveal_receipts.sql",
                                                  "e0046_00_yesterday.sql", "e0047_00_routine_steps.sql"],
    "database/experimental/poll_order/MANIFEST.sha256": ["e0048_00_poll_order.sql"],
    "database/experimental/m11/MANIFEST.sha256": ["e0049_00_reader.sql"],
    "database/experimental/m12/MANIFEST.sha256": ["e0050_00_actions.sql", "e0051_00_phone_reminders.sql"]}
EVIDENCE = (
    "tests/test_m2_feedback_regressions.py",
    "tests/test_m2_review_remediation.py",
    "tests/test_forecast_inventory_manifest.py",
    "tests/calendar_publication_inventory.py",
    *sorted(p.relative_to(ROOT).as_posix() for p in ROOT.glob("docs/evidence/forecast-*/inventory.json")),
    # Native completion packet runners (docs/M2_COMPLETION_NATIVE_PACKET.md); daily_feedback_delta.sh is already listed.
    "tests/integration/rem01_confirmation_native.py",
    "tests/integration/m2_completion_native.py",
    "tests/test_m2_completion_native_static.py",
    "tests/test_lunar_approval_contract.py",
    "tests/duration_availability.sql",
    "scripts/rehearse-release-migration.py",
    "scripts/restore-rem01-rollback.py",
    "scripts/rem01_rollback_verify.py",
    "tests/test_release_rehearsal.py",
    "tests/integration/release_rehearsal_native.py",
    "scripts/publish-lunar-inventory.py",
    "tests/test_publish_lunar_inventory.py",
)


def sha256(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def pinned_migrations():
    """The ordered release migrations, each present and matching its pinned digest."""
    ordered = []
    for line in (ROOT / PINS).read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        _, kind, digest, name = line.split("\t")
        path = {"personal": "database/personal/", "experimental": "database/experimental/stage1/migration/"}[kind] + name
        ordered.append((path, digest))
    for line in (ROOT / UNIFIED).read_text().splitlines():
        digest, name = line.split("  ", 1)
        ordered.append(("database/experimental/unified/" + name, digest))
    names = [Path(path).name for path, _ in ordered]
    expected = ([f"{n:04d}" for n in range(1, 34)] + [f"e0034_{n:02d}" for n in range(10)]
                + [f"e0035_{n:02d}" for n in range(10)])
    if [name[:len(prefix)] for name, prefix in zip(names, expected)] != expected or len(names) != 53:
        raise SystemExit("release migration pins are not the 53 ordered migrations")
    for path, digest in ordered:
        if not (ROOT / path).is_file() or sha256(path) != digest:
            raise SystemExit(f"pinned migration missing or changed: {path}")
    return [path for path, _ in ordered]


def candidate_migrations():
    """The later migration packages, in order, each file present and matching its pin."""
    paths = []
    for manifest, expected in SUFFIX.items():
        lines = [line.split("  ", 1) for line in (ROOT / manifest).read_text().splitlines()]
        if [pair[-1] for pair in lines] != expected:
            raise SystemExit(f"migration ordering differs: {manifest}")
        for digest, name in lines:
            path = (Path(manifest).parent / name).as_posix()
            if not (ROOT / path).is_file() or sha256(path) != digest:
                raise SystemExit(f"candidate migration missing or changed: {path}")
            paths.append(path)
    return paths


def module_file(name):
    for candidate in (name.replace(".", "/") + ".py", name.replace(".", "/") + "/__init__.py"):
        if (ROOT / candidate).is_file():
            return candidate
    return None


def imports(path):
    package = Path(path).parent.as_posix().replace("/", ".")
    found = set()
    for node in ast.walk(ast.parse((ROOT / path).read_text())):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                parts = package.split(".")
                base = ".".join(parts[:len(parts) - node.level + 1])
                module = f"{base}.{node.module}" if node.module else base
            else:
                module = node.module or ""
            names = [module] + [f"{module}.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        else:
            continue
        for name in names:
            if name.split(".")[0] in ("dincharya", "prototypes"):
                target = module_file(name)
                if target:
                    found.add(target)
    return found


def closure(start):
    seen, stack = set(), list(start)
    while stack:
        path = stack.pop()
        if path not in seen:
            seen.add(path)
            stack.extend(imports(path) - seen)
    return seen


def render():
    existing = [line.split("  ", 1)[1] for line in MANIFEST.read_text().splitlines()]
    python = [p for p in existing if p.endswith(".py") and p.split("/")[0] in ("dincharya", "prototypes")]
    release = [*pinned_migrations(), *candidate_migrations(), PINS, UNIFIED, *SUFFIX, *EVIDENCE, *SERVICE]
    found = [path.relative_to(ROOT).as_posix() for folder in ("actions", "api") for path in (ROOT / "dincharya" / folder).glob("*.py")]      # the bot finds these by itself
    added = (closure([*python, *ENTRY_POINTS, *found]) | set(release)) - set(existing)
    paths = existing + sorted(added)
    for path in paths:
        if not (ROOT / path).is_file():
            raise SystemExit(f"missing release file: {path}")
    return "".join(f"{hashlib.sha256((ROOT / p).read_bytes()).hexdigest()}  {p}\n" for p in paths), sorted(added)


def main():
    if subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True).stdout:
        raise SystemExit("working tree is not clean")
    text, added = render()
    if "--check" in sys.argv[1:]:
        raise SystemExit(0 if MANIFEST.read_text() == text else "release manifest differs from the tree")
    MANIFEST.write_text(text)
    print(f"{len(text.splitlines())} entries, {len(added)} added")


if __name__ == "__main__":
    main()
