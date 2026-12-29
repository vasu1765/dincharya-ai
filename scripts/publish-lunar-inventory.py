"""Attended publication of the qualified lunar forecast inventory through the reviewed journal library.

Usage: publish-lunar-inventory.py PLAN OWNER_APPROVED_PLAN_SHA256

Runs inside the pinned application image on the internal Docker network (read-only, checkout mounted read-only at
/repo, ``--socket db``), like daily-cutover.py. The image has no git, so the command never calls it. Host-side
precondition: the operator verifies the checkout is clean at plan["revision"] and runs
``sha256sum --quiet -c docs/daily-release.sha256`` on the host before launching the container. The command then trusts
only file bytes: sha256 of docs/daily-release.sha256 must equal plan["manifest_sha256"], and every listed file
(including this script and the forecast inventory) must match that manifest.

For each of the 60 rules (amanta-01..30, then purnimanta-01..30) the reviewer authorizes the exact qualification and the
publisher then publishes the exact profile, both through ``JournalLunarAdministration``. No authorization, journal or SQL
logic lives here. A rule whose exact grant or publication is already committed in the authenticated journal (current
epoch, exact digests, version 1) is skipped; an interrupted intent is reconciled only through the library's own
``reconcile_committed``; anything else that differs stops. Worker steps never launch Orkestra.

The authorization version is always 1: the database assigns 1 to a profile digest that has no earlier grant
(0028_lunar_algorithm_evidence.sql), and a new forecast window produces new profile digests. The library raises
'journal authorization version mismatch' otherwise, so a wrong value cannot commit.
"""
import argparse
import calendar
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

from dincharya.authority_journal import _open_file, canonical
from dincharya.daily_checkpoint import _stopped
from dincharya.journal_runtime import JournalLunarAdministration
from dincharya.operational_custody import FileHeadCustody, private_bytes, private_root
from dincharya.segmented_journal import SegmentedJournal

SCOPE = "lunar forecast publication"
FIELDS = {
    "scope", "revision", "opens", "expires", "operator_root", "inventory", "inventory_sha256", "bundle",
    "journal", "tip", "custody", "socket", "output", "manifest_sha256",
}
MANIFEST = "docs/daily-release.sha256"
SELF = "scripts/publish-lunar-inventory.py"
LINE = re.compile("([0-9a-f]{64})  ([^\\x00-\\x1f\\\\]+)")
# The newest reviewed period of this checkout: docs/evidence/forecast-YEAR/inventory.json.
INVENTORY = max(p.relative_to(Path(__file__).resolve().parents[1]).as_posix()
                for p in Path(__file__).resolve().parents[1].glob("docs/evidence/forecast-*/inventory.json"))
HEX = re.compile("[0-9a-f]{64}")
AUTHORIZATION_VERSION = 1
MARGIN = 30
DATABASE = "dincharya_personal_candidate"
ROLES = ("personal_journal_attestor", "personal_lunar_reviewer", "personal_lunar_publisher")
RULES = tuple(f"{convention}-{ordinal:02d}" for convention in ("amanta", "purnimanta") for ordinal in range(1, 31))
NAMES = frozenset(f"{rule}.{kind}" for rule in RULES for kind in ("profile", "qualification"))
EVENTS = ("grant_authorization", "profile_publication")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify_checkout(checkout, manifest_pin):
    """Trust only checked file bytes: the pinned manifest, and every file it lists, must match (no git in the image)."""
    raw = (checkout / MANIFEST).read_bytes()
    require(sha256(raw).hexdigest() == manifest_pin and raw.endswith(b"\n"), "exact release manifest")
    listed = {}
    for line in raw.decode().split("\n")[:-1]:
        match = LINE.fullmatch(line)
        require(match is not None, "release manifest line")
        digest, name = match.groups()
        parts = name.split("/")
        require(not name.startswith("/") and all(part not in ("", ".", "..") for part in parts) and name not in listed,
                "release manifest path")
        listed[name] = digest
    require(SELF in listed and INVENTORY in listed, "release manifest lists the publisher and the inventory")
    for name, digest in listed.items():
        path = checkout / name
        require(stat.S_ISREG(path.lstat().st_mode) and path.resolve() == path, "regular release file")
        require(sha256(path.read_bytes()).hexdigest() == digest, "release file matches the manifest")


def protected(path, limit):
    return private_bytes(private_root(path.parent), path.name, limit)


def remaining(plan, margin=0):
    now = time.time()
    require(plan["opens"] <= now < plan["expires"] - margin, "outside exact publication window")
    _stopped(plan["operator_root"])
    return plan["expires"] - now


def expiry(plan):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(plan["expires"]))


def read_plan(path, pin, checkout):
    raw = protected(path, 8192)
    plan = json.loads(raw)
    require(
        HEX.fullmatch(pin) and sha256(raw).hexdigest() == pin and canonical(plan) == raw
        and set(plan) == FIELDS and plan["scope"] == SCOPE
        and type(plan["opens"]) is int and type(plan["expires"]) is int
        and 0 < plan["expires"] - plan["opens"] <= 7200
        and all(type(plan[k]) is str for k in FIELDS - {"opens", "expires"})
        and HEX.fullmatch(plan["inventory_sha256"]),
        "exact owner-approved publication plan",
    )
    require(re.fullmatch("[0-9a-f]{40}", plan["revision"]) and HEX.fullmatch(plan["manifest_sha256"]),
            "exact bound revision and release manifest")
    verify_checkout(checkout, plan["manifest_sha256"])
    require(Path(plan["inventory"]) == checkout / INVENTORY, "committed forecast inventory")
    require(plan["socket"].startswith("/") or plan["socket"] == "db", "reviewed database host")
    paths = [Path(plan[k]) for k in ("operator_root", "bundle", "journal", "tip", "custody")]
    require(all(p.is_absolute() and p.resolve() == p for p in paths)
            and not any(a.is_relative_to(b) or b.is_relative_to(a) for i, a in enumerate(paths) for b in paths[:i]),
            "separate protected custody roots")
    output = Path(plan["output"])
    require(output.is_absolute() and not output.exists() and not output.is_symlink()
            and not output.resolve().is_relative_to(checkout), "new private output path")
    private_root(output.parent)
    remaining(plan)
    return plan


def read_bundle(plan):
    """The 60 rules in deterministic order with every file pinned by the committed inventory."""
    raw = Path(plan["inventory"]).read_bytes()
    require(sha256(raw).hexdigest() == plan["inventory_sha256"], "exact forecast inventory")
    files = json.loads(raw)["files"]
    require(set(files) == NAMES and all(HEX.fullmatch(v) for v in files.values()), "exact 120-file inventory")
    root = private_root(plan["bundle"])
    require(set(os.listdir(root)) == NAMES, "exact 120-file bundle")
    units = []
    for rule in RULES:
        profile, qualification = (private_bytes(root, f"{rule}.{kind}", 65536) for kind in ("profile", "qualification"))
        digests = tuple(sha256(data).hexdigest() for data in (profile, qualification))
        require(digests == (files[f"{rule}.profile"], files[f"{rule}.qualification"]), "bundle file matches inventory")
        require(json.loads(qualification)["profile_sha256"] == digests[0], "qualification names its profile")
        units.append((rule, profile, qualification, *digests))
    return units


def prior_operations(records, units, epoch):
    """Group authenticated journal operations touching these exact digests; anything inexact stops."""
    pins = {d for _, _, _, p, q in units for d in (p, q)}
    found = {}
    for record in records:
        obj = record["object"]
        if record["event"] not in EVENTS or not pins & {obj.get("profile_sha256"), obj.get("qualification_sha256")}:
            continue
        require(record["authority_epoch"] == epoch, "prior operation from another epoch")
        found.setdefault(record["operation_id"], []).append(record)
    by_unit = {}
    for operation, history in found.items():
        first, last = history[0], history[-1]
        key = first["object"]["profile_sha256"], first["object"]["qualification_sha256"]
        require(first["phase"] == "intent" and first["object"]["authorization_version"] == AUTHORIZATION_VERSION
                and key in {(p, q) for _, _, _, p, q in units}, "prior operation matches an exact reviewed pair")
        if last["phase"] != "abort":
            by_unit.setdefault((key, first["event"]), []).append((operation, last["phase"], first))
    require(all(len(v) == 1 for v in by_unit.values()), "one prior operation per exact step")
    return {k: v[0] for k, v in by_unit.items()}


RECOVERY = "STOP stays; owner-reviewed recovery required"


def settled(step, reconcile, rule, label):
    """True when the exact step is committed in the journal AND the database marker exists (checked every time)."""
    if step is None:
        return False
    operation, phase, _ = step
    outcome = reconcile(operation)
    if outcome is None:
        if phase == "commit":
            raise ValueError(f"{rule}: journal {label} commit has no database marker; {RECOVERY}")
        if label == "publication":
            raise ValueError(f"{rule}: pending publication intent has no database marker; {RECOVERY}")
        raise ValueError(f"{rule}: pending grant intent has no database marker; {RECOVERY}")
    return True


def grant_usable(step):
    expires = calendar.timegm(time.strptime(step[2]["evidence"]["expires_at"], "%Y-%m-%dT%H:%M:%SZ"))
    return time.time() + MARGIN < expires


def connect(stack, plan, custody, role):
    import psycopg

    name = role + ".pgpass"
    os.close(_open_file(custody, name, os.O_RDONLY))
    return stack.enter_context(psycopg.connect(
        host=plan["socket"], dbname=DATABASE, user=role, passfile=str(custody / name), autocommit=True,
        connect_timeout=3, options="-c statement_timeout=30000 -c lock_timeout=4000"))


def publish(plan, units):
    require(not any(k.startswith("PG") for k in os.environ), "explicit protected database credentials required")
    custody, tip = private_root(plan["custody"]), FileHeadCustody(private_root(plan["tip"]))
    key = private_bytes(custody, "journal.key", 32)
    require(len(key) == 32, "journal key size")
    journal_path = Path(plan["journal"])
    outcomes = []
    with ExitStack() as stack:
        journal = stack.enter_context(SegmentedJournal.open(journal_path, key, trusted_head=tip.read()))
        journal.bind_tip_custodian(tip)
        epoch = journal.head["authority_epoch"]
        steps = prior_operations(journal.authority_snapshot().records, units, epoch)
        attestor, reviewer, publisher = (connect(stack, plan, custody, role) for role in ROLES)
        live = attestor.execute("SELECT beta.journal_runtime_epoch()").fetchone()[0]
        require(live is not None and str(live) == epoch, "journal epoch equals the live authority epoch")
        admin = JournalLunarAdministration(journal, attestor, reviewer, publisher)
        for rule, profile, qualification, pin, qual in units:
            remaining(plan, MARGIN)
            grant, publication = (steps.get(((pin, qual), event)) for event in EVENTS)
            granted = settled(grant, admin.reviews.reconcile_committed, rule, "grant")
            published = settled(publication, admin.publications.reconcile_committed, rule, "publication")
            require(granted or not published, f"{rule}: publication without a committed grant; {RECOVERY}")
            require(published or not granted or grant_usable(grant),
                    f"{rule}: unpublished grant is expired or too close to expiry; {RECOVERY}")
            if not granted:
                remaining(plan, MARGIN)
                require(admin.authorize(qualification.decode(), qual, AUTHORIZATION_VERSION, expiry(plan))
                        == AUTHORIZATION_VERSION, "exact first grant")
            if not published:
                remaining(plan, MARGIN)
                admin.publish(profile.decode(), pin, qual, AUTHORIZATION_VERSION)
            outcomes.append(dict(rule=rule, profile_sha256=pin, qualification_sha256=qual,
                                 grant="already-authorized" if granted else "authorized",
                                 outcome="already-published" if published else "published"))
    return epoch, outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("owner_approved_plan_sha256")
    args = parser.parse_args()
    os.umask(0o077)
    checkout = Path(__file__).resolve().parents[1]
    plan = read_plan(args.plan, args.owner_approved_plan_sha256, checkout)
    units = read_bundle(plan)
    epoch, outcomes = publish(plan, units)
    counts = {name: sum(o["outcome"] == name for o in outcomes) for name in ("published", "already-published")}
    record = canonical(dict(scope="lunar forecast publication result", revision=plan["revision"],
                            plan_sha256=args.owner_approved_plan_sha256, inventory_sha256=plan["inventory_sha256"],
                            epoch=epoch, authorization_version=AUTHORIZATION_VERSION, counts=counts, rules=outcomes))
    descriptor = os.open(plan["output"], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        output.write(record)
    print(f"PASS lunar forecast inventory: {counts['published']} published, "
          f"{counts['already-published']} already published of {len(outcomes)}; result {sha256(record).hexdigest()}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Only reviewed ValueError reasons are echoed; database and journal errors report type and SQLSTATE alone.
        reason = f": {error}" if type(error) is ValueError else ""
        print(f"STOP: lunar forecast publication failed ({type(error).__name__}{reason}); "
              f"SQLSTATE {getattr(error, 'sqlstate', None) or 'none'}", file=sys.stderr)
        raise SystemExit(1) from None
