#!/usr/bin/env python3
"""Create or validate a review package for explicit repository-owned inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "vasu1765/dincharya-ai"
ADOPTED_MIGRATIONS_SHA256 = "d1e09f76b2438dd54647d5aee8fff599e93413d9719713298034537f3b15976c"
OWNER_PACKAGE_SHA256 = "fc2129393525c66eb62a0f1379ed1c458ea6e312f0037dfce50cb4541120885f"
# The owner approves this exact record digest; see docs/m2-release-readoption.json.
RELEASE_READOPTION_SHA256 = "5fabbf57a8f3101e26b6c69841a1e2de62ae76a6e46e796507a963a4e2f5143d"
# Owner decision D31 (27 December 2026): these three change like all other code. See docs/engineering/M4-PARSER-UNLOCK.md.
UNLOCKED = frozenset(("dincharya/recurring_intent.py", "dincharya/beta_preview.py", "tests/test_beta_cycle1.py"))
MIGRATIONS = (
    "0001_gregorian_occurrences", "0002_occurrence_reminders", "0003_managed_legacy_boundary",
    "0004_telegram_receipts", "0005_synthetic_reconciliation", "0006_synthetic_lunar_approval",
    "0007_lunar_calculation_binding", "0008_lunar_projection_trigger_path",
    "0009_lunar_delivery_status", "0010_synthetic_annual_lunar_rules",
    "0011_synthetic_notification_slots", "0012_synthetic_recurring_automation",
    "0013_synthetic_recurrence_health",
)
CANDIDATES = {
    "tests/integration/m2h_development_schema.sql": ("database_schema", "Invented isolated application schema"),
    "tests/integration/compose.json": ("application_configuration", "Version-pinned disposable services"),
    "telegram-gateway/requirements-m2g.txt": ("application_configuration", "Gateway dependencies for rebuild"),
    "prototypes/panchang/requirements.txt": ("application_configuration", "Hash-pinned astronomical dependencies"),
    "workflows/m2g-lunar-acceptance.json": ("current_workflow", "Repository-owned native signed relay"),
    "dincharya/lunar_service.py": ("security_sensitive_code", "Request signer verification and privileged dispatch"),
    "scripts/check-safe-source.py": ("security_sensitive_code", "Explicit safe-file admission check"),
    **{f"database/migrations/{name}.sql": ("database_migration", "Ordered additive SQL") for name in MIGRATIONS},
}
RECORDS = (
    ("legacy-current", "current_workflow", "archived", "Four current versions recorded in repository evidence"),
    ("legacy-published", "published_workflow", "awaiting_review", "Publication identity is distinct from current"),
    ("legacy-history", "historical_workflow", "archived", "94 versions recorded. Historical bodies are outside this review."),
    ("legacy-code", "executable_code_node", "excluded", "Seven bodies require separate read and execution authorization"),
    ("legacy-state", "runtime_state", "excluded", "Scheduler state, credentials and volumes are outside reconstruction"),
    ("original-schema", "database_schema", "awaiting_review", "Exact Cycle 4 WSL acceptance is scoped and preserved"),
    ("old-manifest", "historical_provenance", "archived", "Original index unavailable. Existing reports preserved."),
)


def read_source(name):
    path = ROOT / name
    if name not in CANDIDATES or path.resolve() != path or not path.is_file():
        raise ValueError("Expected an explicitly registered repository artifact")
    return path.read_bytes()


def validate_native_workflow(data):
    workflow = json.loads(data)
    nodes = workflow.get("nodes")
    expected = {"n8n-nodes-base.webhook", "n8n-nodes-base.httpRequest"}
    if (not isinstance(nodes, list) or len(nodes) != 2 or {node.get("type") for node in nodes} != expected
            or any(node.get("credentials") for node in nodes) or workflow.get("active") is not False):
        raise ValueError("Only the inactive native fixture relay belongs in this package")


def propose(commit):
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("Require an exact Git commit for the starting checkpoint")
    entries = []
    for name, (category, purpose) in sorted(CANDIDATES.items()):
        data = read_source(name)
        if category == "current_workflow":
            validate_native_workflow(data)
        entries.append(dict(path=name, kind=category, purpose=purpose,
                            origin=REPOSITORY, version=f"git-blob:{git_blob(data)}",
                            sha256=hashlib.sha256(data).hexdigest(), status="awaiting_review",
                            scope="synthetic_reconstruction"))
    return dict(version=1, checkpoint=commit, review=dict(status="awaiting_review", owner_decision=None),
                artifacts=entries, legacy=[dict(id=key, kind=kind, status=status, note=note,
                                                  version=None, sha256=None, origin="preserved_repository_evidence")
                                            for key, kind, status, note in RECORDS])


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()


def package_bytes(package):
    return (json.dumps(package, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()


def validate_decisions(package, body, decisions):
    keys = {row["path"]: row["sha256"] for row in package["artifacts"]}
    if (set(decisions) != {"version", "package_sha256", "review", "decisions"} or decisions["version"] != 1
            or decisions["package_sha256"] != hashlib.sha256(body).hexdigest()
            or not re.fullmatch(r"https://github\.com/vasu1765/dincharya-ai/pull/[1-9]\d*(?:#[-\w]+)?",
                                decisions["review"])):
        raise ValueError("Review must identify this exact package and link to repository approval")
    seen = set()
    for row in decisions["decisions"]:
        path = row["path"]
        if (set(row) != {"path", "sha256", "status", "reason"} or path not in keys or path in seen
                or row["sha256"] != keys[path]
                or row["status"] not in {"adopted", "replaced", "archived", "excluded", "awaiting_review"}
                or not isinstance(row["reason"], str) or not 1 <= len(row["reason"].strip()) <= 500):
            raise ValueError("Invalid or ambiguous artifact decision")
        seen.add(path)
    if seen != set(keys):
        raise ValueError("Record a decision for each candidate, including any still awaiting review")


def release_readoptions(artifacts, statuses):
    """The owner's M2 release re-adoption: exact new bytes for adopted artifacts, each bound to its reviewed bytes."""
    path = ROOT / "docs/m2-release-readoption.json"
    body = path.read_bytes()
    if path.resolve() != path or hashlib.sha256(body).hexdigest() != RELEASE_READOPTION_SHA256:
        raise ValueError("Owner-approved release re-adoption changed")
    record = json.loads(body)
    reviewed = {row["path"]: row for row in artifacts}
    if (set(record) != {"version", "base_package_sha256", "review", "accepted_revision", "readoptions"}
            or record["version"] != 1 or record["base_package_sha256"] != OWNER_PACKAGE_SHA256
            or not re.fullmatch(r"https://github\.com/vasu1765/dincharya-ai/pull/[1-9]\d*", record["review"])
            or not re.fullmatch(r"[0-9a-f]{40}", record["accepted_revision"])):
        raise ValueError("Release re-adoption must extend the owner-reviewed package")
    readopted = {}
    for row in record["readoptions"]:
        prior = reviewed.get(row["path"])
        if (set(row) != {"path", "prior_sha256", "sha256", "blob", "status", "reason"} or prior is None
                or row["path"] in readopted or statuses[row["path"]] != "adopted" or row["status"] != "adopted"
                or row["prior_sha256"] != prior["current_sha256"] or not 1 <= len(row["reason"].strip()) <= 500):
            raise ValueError("Invalid release re-adoption")
        readopted[row["path"]] = (row["sha256"], row["blob"])
    return readopted


def verify_closeout():
    # Preserve and validate the earlier review package separately.
    proposal_path = ROOT / "docs/evidence/m2-source-disposition.json"
    decision_path = ROOT / "docs/m2-integrated-owner-decisions.json"
    checksum_path = ROOT / "docs/daily-release.sha256"
    for path in (proposal_path, decision_path, checksum_path):
        if path.resolve() != path:
            raise ValueError("Closeout review records must be repository files")
    body = proposal_path.read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    if digest != OWNER_PACKAGE_SHA256:
        raise ValueError("Owner-reviewed proposal digest changed")
    proposal = json.loads(body)
    artifacts = proposal["artifacts"]
    package = {"artifacts": [{"path": r["path"], "sha256": r["current_sha256"]} for r in artifacts]}
    decisions = json.loads(decision_path.read_bytes())
    validate_decisions(package, body, decisions)
    expected = {"propose_repository_dependency": "adopted", "retain_development_or_historical_evidence": "archived",
                "exclude_from_activation_scope": "excluded", "propose_inactive_relay_lineage_review": "awaiting_review"}
    statuses = {r["path"]: r["status"] for r in decisions["decisions"]}
    if len(artifacts) != 72 or any(statuses[r["path"]] != expected[r["proposed_disposition"]] for r in artifacts):
        raise ValueError("Closeout disposition differs from owner scope")
    readopted = release_readoptions(artifacts, statuses)
    for row in artifacts:
        path = ROOT / row["path"]
        if not path.is_relative_to(ROOT) or path.resolve() != path or not path.is_file():
            raise ValueError("Closeout artifact path changed")
        if row["path"] in UNLOCKED:
            continue
        content = path.read_bytes()
        expected = readopted.get(row["path"], (row["current_sha256"], row["current_blob"]))
        if (hashlib.sha256(content).hexdigest(), git_blob(content)) != expected:
            raise ValueError("Owner-reviewed artifact bytes changed")
    # Verify the options-pinned migrations against the adopted release manifest.
    # The artifact manifest itself is immutable. The new release register adds evidence.
    pinned = ROOT / "docs/evidence/m2-adopted-migrations.sha256"
    if pinned.resolve() != pinned:
        raise ValueError("Migration evidence must be a repository file")
    migrations = pinned.read_bytes()
    if hashlib.sha256(migrations).hexdigest() != ADOPTED_MIGRATIONS_SHA256:
        raise ValueError("Adopted migration register changed")
    manifest = set(checksum_path.read_text().splitlines())
    reviewed = migrations.decode("ascii").splitlines()
    if len(reviewed) != 29 or not set(reviewed) <= manifest:
        raise ValueError("Release register lacks the adopted migration chain")
    for number, line in enumerate(reviewed, 1):
        expected_hash, name = line.split("  ", 1)
        path = ROOT / name
        if (not re.fullmatch(rf"database/personal/{number:04d}_[a-z0-9_]+\.sql", name)
                or path.resolve() != path or hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash):
            raise ValueError("Ordered adopted migration bytes changed")
    print(f"PASS M2 owner disposition {digest} artifacts=72 unlocked={len(UNLOCKED)} adopted_migrations=29")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--propose-at", metavar="COMMIT")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--verify-decisions", action="store_true")
    mode.add_argument("--verify-m2-closeout", action="store_true")
    options = parser.parse_args()
    try:
        if options.verify_m2_closeout:
            verify_closeout()
        elif options.propose_at:
            sys.stdout.buffer.write(package_bytes(propose(options.propose_at)))
        else:
            path = ROOT / "docs/m2b-repository-review.json"
            if path.resolve() != path:
                raise ValueError("Review package must be a repository file")
            body = path.read_bytes()
            package = json.loads(body)
            if package_bytes(propose(package["checkpoint"])) != body:
                raise ValueError("Review package or artifact digest changed")
            if options.verify_decisions:
                record = ROOT / "docs/m2b-owner-decisions.json"
                if record.resolve() != record:
                    raise ValueError("Review decisions must be a repository file")
                validate_decisions(package, body, json.loads(record.read_text()))
            print("PASS repository source package " + hashlib.sha256(body).hexdigest())
    except (ValueError, OSError, KeyError, TypeError):
        raise SystemExit("Source package validation failed; inspect the registered review inputs.") from None


if __name__ == "__main__":
    main()
