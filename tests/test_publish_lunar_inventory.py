"""Offline contract of the attended lunar forecast publication command, with invented data and fakes only."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from dincharya.authority_journal import canonical

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    TOOL = runpy.run_path(str(ROOT / "scripts/publish-lunar-inventory.py"))
EPOCH = "11111111-1111-4111-8111-111111111111"
REVISION = "a" * 40


def pair(name):
    profile = canonical({"rule": name})
    qualification = canonical({"profile_sha256": sha256(profile).hexdigest(), "candidate_sha256": "c" * 64})
    return profile, qualification


def unit(name):
    profile, qualification = pair(name)
    return name, profile, qualification, sha256(profile).hexdigest(), sha256(qualification).hexdigest()


UNITS = [unit("amanta-01"), unit("amanta-02")]


def record(operation, event, phase, unit_, evidence=None, epoch=EPOCH, version=1):
    return dict(operation_id=operation, event=event, phase=phase, authority_epoch=epoch,
                object=dict(profile_sha256=unit_[3], qualification_sha256=unit_[4], authorization_version=version),
                evidence=evidence or {})


def grant(operation, phase, unit_, expires="2099-01-01T00:00:00Z"):
    return record(operation, "grant_authorization", phase, unit_, dict(expires_at=expires))


def publication(operation, phase, unit_):
    return record(operation, "profile_publication", phase, unit_)


class FakeJournal:
    head = dict(authority_epoch=EPOCH)

    def __init__(self, records=()):
        self.records, self.bound = list(records), None

    def authority_snapshot(self):
        return Mock(records=self.records)

    def bind_tip_custodian(self, tip):
        self.bound = tip

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSegmented:
    def __init__(self, records=()):
        self.journal = FakeJournal(records)
        self.opened = []

    def open(self, path, key, trusted_head=None):
        self.opened.append((path, key, trusted_head))
        return self.journal


class FakeAdmin:
    def __init__(self, journal, attestor, reviewer, publisher, log, markers):
        self.log = log
        self.reviews = Mock(reconcile_committed=lambda op: log.append(("reconcile-grant", op)) or markers.get(op))
        self.publications = Mock(reconcile_committed=lambda op: log.append(("reconcile-publish", op)) or markers.get(op))

    def authorize(self, qualification, digest, version, expires):
        self.log.append(("authorize", qualification, digest, version, expires))
        return version

    def publish(self, artifact, profile_digest, qualification_digest, version):
        self.log.append(("publish", artifact, profile_digest, qualification_digest, version))


class Fixture:
    def __init__(self, test, records=(), epoch=EPOCH, markers=None, stopped=None):
        self.log, self.segmented = [], FakeSegmented(records)
        directory = test.enterContext(TemporaryDirectory())
        self.base = Path(directory).resolve()
        attestor = Mock()
        attestor.execute.return_value.fetchone.return_value = (UUID(epoch),)
        self.connections = iter((attestor, Mock(), Mock()))
        tip = Mock(read=Mock(return_value=dict(head=1)))
        self.stopped = stopped or Mock()
        markers = markers or {}
        self.patch = patch.dict(TOOL["publish"].__globals__, {
            "SegmentedJournal": self.segmented, "FileHeadCustody": Mock(return_value=tip),
            "private_root": lambda p: Path(p), "private_bytes": Mock(return_value=b"k" * 32),
            "connect": lambda stack, plan, custody, role: next(self.connections),
            "JournalLunarAdministration": lambda *a: FakeAdmin(*a, self.log, markers),
            "_stopped": self.stopped,
        })
        self.tip = tip

    def plan(self, **changes):
        now = int(time.time())
        plan = dict(scope="lunar forecast publication", revision=REVISION, opens=now - 10, expires=now + 3600,
                    operator_root=str(self.base / "o"), inventory="/i", inventory_sha256="d" * 64,
                    bundle=str(self.base / "b"), journal=str(self.base / "j"), tip=str(self.base / "t"),
                    custody=str(self.base / "c"), socket="db", output=str(self.base / "out" / "result.json"),
                    manifest_sha256="e" * 64)
        plan.update(changes)
        return plan

    def run(self, units=UNITS, **changes):
        with self.patch:
            return TOOL["publish"](self.plan(**changes), units)


class PlanTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.base = Path(directory).resolve()
        for name in ("o", "b", "j", "t", "c", "out"):
            (self.base / name).mkdir(mode=0o700)
        self.checkout = self.base / "checkout"
        self.fix = Fixture(self)
        self.fix.base = self.base
        self.files = {TOOL["SELF"]: b"tool", TOOL["INVENTORY"]: b"{}", "docs/other.txt": b"other"}
        self.write_manifest()

    def write_manifest(self, extra=(), files=None):
        """Write the checkout files and a manifest over them; extra raw lines are appended."""
        self.files = files or self.files
        lines = []
        for name, data in self.files.items():
            path = self.checkout / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            lines.append(f"{sha256(data).hexdigest()}  {name}")
        raw = ("\n".join([*lines, *extra]) + "\n").encode()
        (self.checkout / TOOL["MANIFEST"]).write_bytes(raw)
        self.manifest_sha256 = sha256(raw).hexdigest()

    def read(self, mutate=None, raw=None, pin=None, stopped=None):
        plan = self.fix.plan(inventory=str(self.checkout / TOOL["INVENTORY"]), manifest_sha256=self.manifest_sha256)
        if mutate:
            mutate(plan)
        data = raw if raw is not None else canonical(plan)
        replacements = {"protected": Mock(return_value=data), "_stopped": stopped or Mock(),
                        "private_root": lambda p: Path(p)}
        with patch.dict(TOOL["read_plan"].__globals__, replacements):
            return TOOL["read_plan"](self.base / "plan.json", pin or sha256(data).hexdigest(), self.checkout)

    def test_exact_plan_is_accepted(self):
        self.assertEqual(self.read()["scope"], "lunar forecast publication")

    def test_scope_fields_pin_canonical_and_window_are_exact(self):
        def mutate(**changes):
            return lambda plan: plan.update(changes)

        cases = {
            "scope": dict(mutate=mutate(scope="other")),
            "extra field": dict(mutate=mutate(version=1)),
            "missing field": dict(mutate=lambda plan: plan.pop("output")),
            "wrong pin": dict(pin="0" * 64),
            "non-canonical": dict(raw=json.dumps(self.fix.plan(), indent=1).encode()),
            "window too long": dict(mutate=lambda plan: plan.update(expires=plan["opens"] + 7201)),
            "window empty": dict(mutate=lambda plan: plan.update(expires=plan["opens"])),
            "float window": dict(mutate=lambda plan: plan.update(expires=float(plan["expires"]))),
            "expired": dict(mutate=lambda plan: plan.update(opens=1, expires=2)),
            "not yet open": dict(mutate=lambda plan: plan.update(opens=plan["opens"] + 600)),
            "short revision": dict(mutate=mutate(revision="b" * 39)),
            "uppercase revision": dict(mutate=mutate(revision="B" * 40)),
            "wrong manifest pin": dict(mutate=mutate(manifest_sha256="0" * 64)),
            "short manifest pin": dict(mutate=mutate(manifest_sha256=self.manifest_sha256[:63])),
            "missing manifest pin": dict(mutate=lambda plan: plan.pop("manifest_sha256")),
            "extra git field": dict(mutate=mutate(git_status="")),
            "other inventory": dict(mutate=mutate(inventory="/elsewhere/inventory.json")),
            "bad host": dict(mutate=mutate(socket="localhost")),
            "overlapping roots": dict(mutate=lambda plan: plan.update(tip=str(self.base / "c" / "t"))),
            "existing output": dict(mutate=mutate(output=str(self.base / "out"))),
            "short inventory pin": dict(mutate=mutate(inventory_sha256="d" * 63)),
        }
        for label, kwargs in cases.items():
            with self.subTest(label), self.assertRaises((ValueError, OSError)):
                self.read(**kwargs)

    def test_altered_listed_file_refuses(self):
        (self.checkout / "docs/other.txt").write_bytes(b"altered")
        with self.assertRaises(ValueError):
            self.read()

    def test_unsafe_missing_or_unlisted_manifest_entries_refuse(self):
        good = sha256(b"x").hexdigest()
        files = dict(self.files)
        cases = {
            "dotdot": dict(extra=[f"{good}  docs/../scripts/x"]),
            "absolute": dict(extra=[f"{good}  /etc/passwd"]),
            "single space": dict(extra=[f"{good} docs/other.txt"]),
            "uppercase digest": dict(extra=[f"{good.upper()}  docs/z"]),
            "duplicate": dict(extra=[f"{sha256(b'other').hexdigest()}  docs/other.txt"]),
            "unlisted file": dict(extra=[f"{good}  docs/absent.txt"]),
            "no publisher": dict(files={k: v for k, v in files.items() if k != TOOL["SELF"]}),
            "no inventory": dict(files={k: v for k, v in files.items() if k != TOOL["INVENTORY"]}),
        }
        for label, kwargs in cases.items():
            self.write_manifest(**kwargs)
            with self.subTest(label), self.assertRaises((ValueError, OSError)):
                self.read()
            self.write_manifest(files=files)

    def test_symlinked_listed_file_refuses(self):
        target = self.checkout / "docs/other.txt"
        link = self.checkout / "docs/link.txt"
        link.symlink_to(target)
        self.write_manifest(extra=[f"{sha256(b'other').hexdigest()}  docs/link.txt"])
        with self.assertRaises(ValueError):
            self.read()

    def test_no_git_or_subprocess_is_ever_invoked(self):
        self.assertNotIn("subprocess", TOOL["read_plan"].__globals__)
        self.assertNotIn("command", TOOL["read_plan"].__globals__)
        with patch("subprocess.run", side_effect=AssertionError("git invoked")), \
                patch("subprocess.Popen", side_effect=AssertionError("process spawned")), \
                patch("os.system", side_effect=AssertionError("shell spawned")):
            self.assertEqual(self.read()["revision"], REVISION)

    def test_missing_stop_refuses(self):
        with self.assertRaises(FileNotFoundError):
            self.read(stopped=Mock(side_effect=FileNotFoundError))


class BundleTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.base = Path(directory).resolve()
        self.bundle = self.base / "bundle"
        self.bundle.mkdir(mode=0o700)
        self.files = {}
        for rule in TOOL["RULES"]:
            profile, qualification = pair(rule)
            for kind, data in (("profile", profile), ("qualification", qualification)):
                (self.bundle / f"{rule}.{kind}").write_bytes(data)
                (self.bundle / f"{rule}.{kind}").chmod(0o600)
                self.files[f"{rule}.{kind}"] = sha256(data).hexdigest()
        self.write_inventory()

    def write_inventory(self, files=None):
        self.inventory = self.base / "inventory.json"
        self.inventory.write_bytes(json.dumps({"files": files or self.files}).encode())
        self.raw_sha = sha256(self.inventory.read_bytes()).hexdigest()

    def read(self, sha=None):
        plan = dict(inventory=str(self.inventory), inventory_sha256=sha or self.raw_sha, bundle=str(self.bundle))
        return TOOL["read_bundle"](plan)

    def test_exact_bundle_gives_sixty_ordered_rules(self):
        units = self.read()
        self.assertEqual([u[0] for u in units], list(TOOL["RULES"]))
        self.assertEqual((units[0][0], units[30][0], units[-1][0]), ("amanta-01", "purnimanta-01", "purnimanta-30"))
        self.assertEqual(len(units), 60)

    def test_inventory_pin_missing_extra_altered_and_foreign_files_refuse(self):
        with self.assertRaises(ValueError):
            self.read(sha="0" * 64)
        (self.bundle / "amanta-01.profile").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.read()
        (self.bundle / "amanta-01.profile").write_bytes(pair("amanta-01")[0])
        (self.bundle / "extra.txt").write_bytes(b"x")
        (self.bundle / "extra.txt").chmod(0o600)
        with self.assertRaises(ValueError):
            self.read()
        (self.bundle / "extra.txt").unlink()
        (self.bundle / "purnimanta-30.qualification").unlink()
        with self.assertRaises(ValueError):
            self.read()

    def test_inventory_must_list_exactly_the_reviewed_names(self):
        files = dict(self.files)
        files.pop("amanta-01.profile")
        self.write_inventory(files)
        with self.assertRaises(ValueError):
            self.read()

    def test_qualification_must_name_its_profile(self):
        profile = pair("amanta-01")[0]
        wrong = canonical({"profile_sha256": "e" * 64})
        (self.bundle / "amanta-01.qualification").write_bytes(wrong)
        self.files["amanta-01.qualification"] = sha256(wrong).hexdigest()
        self.write_inventory()
        with self.assertRaises(ValueError):
            self.read()
        self.assertEqual(sha256(profile).hexdigest(), self.files["amanta-01.profile"])


class PublishTests(unittest.TestCase):
    def test_order_and_exact_arguments(self):
        fix = Fixture(self)
        epoch, outcomes = fix.run(expires=int(time.time()) + 3600)
        self.assertEqual(epoch, EPOCH)
        self.assertEqual([c[0] for c in fix.log], ["authorize", "publish", "authorize", "publish"])
        for index, (name, profile, qualification, pin, qual) in enumerate(UNITS):
            self.assertEqual(fix.log[2 * index][1:4], (qualification.decode(), qual, 1))
            self.assertRegex(fix.log[2 * index][4], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            self.assertEqual(fix.log[2 * index + 1], ("publish", profile.decode(), pin, qual, 1))
        self.assertEqual([o["outcome"] for o in outcomes], ["published", "published"])
        self.assertEqual(fix.segmented.journal.bound, fix.tip)
        self.assertEqual(fix.segmented.opened[0][2], dict(head=1))

    def test_expiry_is_derived_from_the_plan_window(self):
        fix = Fixture(self)
        plan = fix.plan(expires=int(time.time()) + 3600)
        with fix.patch:
            TOOL["publish"](plan, UNITS[:1])
        self.assertEqual(fix.log[0][4], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(plan["expires"])))

    def test_epoch_mismatch_refuses_before_any_grant(self):
        fix = Fixture(self, epoch="22222222-2222-4222-8222-222222222222")
        with self.assertRaises(ValueError):
            fix.run()
        self.assertEqual(fix.log, [])

    def test_missing_live_epoch_refuses(self):
        fix = Fixture(self)
        attestor = next(fix.connections)
        attestor.execute.return_value.fetchone.return_value = (None,)
        fix.connections = iter((attestor, Mock(), Mock()))
        with self.assertRaises(ValueError):
            fix.run()
        self.assertEqual(fix.log, [])

    def test_resume_skips_exactly_committed_items(self):
        first, second = UNITS
        records = [grant("g1", "intent", first), grant("g1", "commit", first),
                   publication("p1", "intent", first), publication("p1", "commit", first),
                   grant("g2", "intent", second), grant("g2", "commit", second)]
        fix = Fixture(self, records, markers={"g1": "1", "p1": "published", "g2": "1"})
        _, outcomes = fix.run()
        self.assertEqual([c for c in fix.log if c[0] in ("authorize", "publish")], [("publish", second[1].decode(), second[3], second[4], 1)])
        self.assertEqual([(o["grant"], o["outcome"]) for o in outcomes],
                         [("already-authorized", "already-published"), ("already-authorized", "published")])

    def test_interrupted_intent_is_reconciled_only_through_the_library(self):
        first = UNITS[0]
        records = [grant("g1", "intent", first), grant("g1", "commit", first), publication("p1", "intent", first)]
        fix = Fixture(self, records, markers={"g1": "1", "p1": "published"})
        _, outcomes = fix.run()
        self.assertIn(("reconcile-publish", "p1"), fix.log)
        self.assertEqual(outcomes[0]["outcome"], "already-published")
        self.assertNotIn(("publish", first[1].decode(), first[3], first[4], 1), fix.log)

    def test_unresolved_intent_without_marker_stops_before_any_call(self):
        first = UNITS[0]
        fix = Fixture(self, [grant("g1", "intent", first)])
        with self.assertRaises(ValueError):
            fix.run()
        self.assertEqual([c[0] for c in fix.log], ["reconcile-grant"])

    def test_conflicting_prior_operations_stop(self):
        first = UNITS[0]
        other_epoch = "33333333-3333-4333-8333-333333333333"
        cases = {
            "other epoch": [grant("g1", "commit", first)] + [dict(grant("g0", "commit", first), authority_epoch=other_epoch)],
            "other version": [record("g1", "grant_authorization", "intent", first, version=2)],
            "unknown pair": [record("g1", "grant_authorization", "intent",
                                    (None, None, None, first[3], "f" * 64))],
            "two live grants": [grant("g1", "intent", first), grant("g1", "commit", first),
                                grant("g2", "intent", first), grant("g2", "commit", first)],
            "publication without grant": [publication("p1", "intent", first), publication("p1", "commit", first)],
            "expired unpublished grant": [grant("g1", "intent", first, "2000-01-01T00:00:00Z"),
                                              grant("g1", "commit", first, "2000-01-01T00:00:00Z")],
        }
        for label, records in cases.items():
            with self.subTest(label):
                fix = Fixture(self, records, markers={"g1": "1", "p1": "published"})
                with self.assertRaises(ValueError) as caught:
                    fix.run()
                self.assertNotIn("window", str(caught.exception))
                self.assertNotIn("authorize", [c[0] for c in fix.log])
                self.assertNotIn("publish", [c[0] for c in fix.log])

    def test_aborted_grant_is_treated_as_absent(self):
        first = UNITS[0]
        fix = Fixture(self, [grant("g1", "intent", first), grant("g1", "abort", first)])
        fix.run(units=[first])
        self.assertEqual([c[0] for c in fix.log], ["authorize", "publish"])

    def test_stop_removed_mid_run_stops_before_next_rule(self):
        fix = Fixture(self, stopped=Mock(side_effect=[None, None, None, None, FileNotFoundError("STOP")]))
        with self.assertRaises(FileNotFoundError):
            fix.run()
        self.assertEqual([c[0] for c in fix.log], ["authorize", "publish"])

    def test_stop_between_authorize_and_publish_stops_before_publish(self):
        fix = Fixture(self, stopped=Mock(side_effect=[None, None, FileNotFoundError("STOP")]))
        with self.assertRaises(FileNotFoundError):
            fix.run()
        self.assertEqual([c[0] for c in fix.log], ["authorize"])

    def test_stop_before_authorize_stops_before_any_operation(self):
        fix = Fixture(self, stopped=Mock(side_effect=[None, FileNotFoundError("STOP")]))
        with self.assertRaises(FileNotFoundError):
            fix.run()
        self.assertEqual(fix.log, [])

    def test_committed_step_without_database_marker_stops_before_any_operation(self):
        first = UNITS[0]
        for records, markers in (([grant("g1", "intent", first), grant("g1", "commit", first)], {}),
                                 ([grant("g1", "intent", first), grant("g1", "commit", first),
                                   publication("p1", "intent", first), publication("p1", "commit", first)],
                                  {"g1": "1"})):
            fix = Fixture(self, records, markers=markers)
            with self.assertRaises(ValueError) as caught:
                fix.run()
            self.assertIn("no database marker", str(caught.exception))
            self.assertNotIn("authorize", [c[0] for c in fix.log])
            self.assertNotIn("publish", [c[0] for c in fix.log])

    def test_pending_publication_without_marker_names_rule_and_recovery(self):
        first = UNITS[0]
        fix = Fixture(self, [grant("g1", "intent", first), grant("g1", "commit", first),
                             publication("p1", "intent", first)], markers={"g1": "1"})
        with self.assertRaises(ValueError) as caught:
            fix.run()
        self.assertEqual(str(caught.exception),
                         "amanta-01: pending publication intent has no database marker; "
                         "STOP stays; owner-reviewed recovery required")
        self.assertEqual([c[0] for c in fix.log], ["reconcile-grant", "reconcile-publish"])

    def test_expired_or_near_expiry_unpublished_grant_names_rule_and_recovery(self):
        first = UNITS[0]
        soon = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 5))
        for expires in ("2000-01-01T00:00:00Z", soon):
            fix = Fixture(self, [grant("g1", "intent", first, expires), grant("g1", "commit", first, expires)],
                          markers={"g1": "1"})
            with self.assertRaises(ValueError) as caught:
                fix.run()
            self.assertEqual(str(caught.exception),
                             "amanta-01: unpublished grant is expired or too close to expiry; "
                             "STOP stays; owner-reviewed recovery required")
            self.assertNotIn("authorize", [c[0] for c in fix.log])
            self.assertNotIn("publish", [c[0] for c in fix.log])

    def test_environment_credentials_are_refused(self):
        fix = Fixture(self)
        with patch.dict(os.environ, {"PGPASSWORD": "x"}), self.assertRaises(ValueError):
            fix.run()
        self.assertEqual(fix.log, [])


class MainTests(unittest.TestCase):
    def test_result_is_owner_only_canonical_and_pass_line_has_no_secret(self):
        directory = self.enterContext(TemporaryDirectory())
        output = Path(directory).resolve() / "result.json"
        plan = dict(revision=REVISION, inventory_sha256="d" * 64, output=str(output))
        outcomes = [dict(rule="amanta-01", profile_sha256="a" * 64, qualification_sha256="b" * 64,
                         grant="authorized", outcome="published"),
                    dict(rule="amanta-02", profile_sha256="c" * 64, qualification_sha256="d" * 64,
                         grant="already-authorized", outcome="already-published")]
        main = TOOL["main"]
        replacements = {"read_plan": Mock(return_value=plan), "read_bundle": Mock(return_value=UNITS),
                        "publish": Mock(return_value=(EPOCH, outcomes))}
        with patch.dict(main.__globals__, replacements), patch.object(sys, "argv", ["x", "/plan", "e" * 64]), \
                patch("builtins.print") as printed:
            main()
        raw = output.read_bytes()
        result = json.loads(raw)
        self.assertEqual(canonical(result), raw)
        self.assertEqual(oct(output.stat().st_mode & 0o777), "0o600")
        self.assertEqual(result["counts"], {"published": 1, "already-published": 1})
        self.assertEqual(result["authorization_version"], 1)
        line = printed.call_args[0][0]
        self.assertTrue(line.startswith("PASS lunar forecast inventory: 1 published, 1 already published of 2"))
        with patch.dict(main.__globals__, replacements), patch.object(sys, "argv", ["x", "/plan", "e" * 64]), \
                self.assertRaises(FileExistsError):
            main()


if __name__ == "__main__":
    unittest.main()
