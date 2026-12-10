"""Offline contract of the schema-0032 release migration rehearsal runner, with invented data only."""
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from dincharya.authority_journal import canonical

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    RUNNER = runpy.run_path(str(ROOT / "scripts/rehearse-release-migration.py"))
CONTAINER, NONCE, DIGEST = "b" * 64, "c" * 24, "a" * 64
COLUMNS = "\n".join(f"t{chr(97 + i // 26)}{chr(97 + i % 26)} id body" for i in range(52)) + "\noccurrence id generation"
BEFORE = "\n".join(f"t{chr(97 + i // 26)}{chr(97 + i % 26)}|1|{'f' * 64}" for i in range(52)) + f"\noccurrence|3|{'e' * 64}"


class ReleaseChainTests(unittest.TestCase):
    def test_chain_is_0033_then_e0034_then_e0035_and_every_file_matches_its_pin(self):
        chain = RUNNER["release_chain"](ROOT)
        names = [path.name for path, _ in chain]
        self.assertEqual(len(names), 21)
        self.assertTrue(names[0].startswith("0033_"))
        self.assertEqual([n[:8] for n in names[1:]],
                         [f"e0034_{n:02d}" for n in range(10)] + [f"e0035_{n:02d}" for n in range(10)])
        manifest = (ROOT / "docs/daily-release.sha256").read_text()
        for path, digest in chain:
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest)
            self.assertIn(f"{digest}  {path.relative_to(ROOT)}", manifest)

    def test_a_changed_migration_is_refused_before_any_container(self):
        with TemporaryDirectory() as temp:
            copy = Path(temp) / "src"
            for part in ("database",):
                shutil.copytree(ROOT / part, copy / part)
            target = next((copy / "database/experimental/unified").glob("e0035_04_*.sql"))
            target.write_text(target.read_text() + "\n-- changed\n")
            with self.assertRaisesRegex(ValueError, "pinned release migration"):
                RUNNER["release_chain"](copy)

    def test_router_probe_is_the_exact_live_attachment_predicate_plus_gateway_execute(self):
        source = (ROOT / "dincharya/daily_live.py").read_text()
        body = source[source.index("def configure_conflict_router"):source.index("from dincharya.conflict_action_routing")]
        self.assertEqual(tuple(re.findall(r"to_regprocedure\('([^']+)'\)", body)), RUNNER["ROUTER_FUNCTIONS"])
        probe = RUNNER["router_sql"]()
        for function in RUNNER["ROUTER_FUNCTIONS"]:
            self.assertIn(f"has_function_privilege('personal_gateway','{function}','EXECUTE')", probe)

    def test_fingerprint_uses_only_the_pre_migration_columns_and_rejects_identifiers(self):
        query = RUNNER["fingerprint_sql"]({"occurrence": ["id", "starts"]})
        self.assertIn('ROW("id","starts")', query)
        self.assertNotIn("generation", query)
        for bad in ({"occ;drop": ["id"]}, {"occurrence": ['id"x']}, {"occurrence": []}, {}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                RUNNER["fingerprint_sql"](bad)


class PlanTests(unittest.TestCase):
    def plan(self, **changes):
        value = dict(scope="schema-0032 migration rehearsal", revision="1" * 40, host="h", opens=1, expires=7201,
                     operator_root="/o", archive_root="/a", archive_sha256=DIGEST, recipient_pem="/c",
                     recipient_sha256=DIGEST, recovery_key="/k", output="/out")
        value.update(changes)
        return canonical({k: v for k, v in value.items() if v is not None})

    def read(self, raw, pin=None):
        command = Mock(side_effect=[b"1" * 40, b"", b"h", b"tmpfs"])
        with patch.dict(RUNNER["read_plan"].__globals__, {"protected": Mock(return_value=raw),
                                                          "remaining": Mock(return_value=100), "command": command}):
            return RUNNER["read_plan"](Path("/p"), pin or sha256(raw).hexdigest(), ROOT)

    def test_exact_plan_is_accepted(self):
        self.assertEqual(self.read(self.plan())["scope"], "schema-0032 migration rehearsal")

    def test_other_scopes_fields_windows_or_digests_are_refused(self):
        for raw, pin in (
            (self.plan(scope="pre-0033 rollback restore only"), None),
            (self.plan(capture="/x"), None),
            (self.plan(output=None), None),
            (self.plan(expires=7202), None),
            (self.plan(), "0" * 64),
            (json.dumps(json.loads(self.plan()), indent=1).encode(), None),
        ):
            with self.subTest(raw=raw[:40]), self.assertRaisesRegex(ValueError, "owner-approved rehearsal plan"):
                self.read(raw, pin)


class RehearsalTests(unittest.TestCase):
    def run_rehearsal(self, fail=None):
        real_tmp = TemporaryDirectory
        with real_tmp() as temp:
            root = Path(temp)
            output = root / "output"
            output.mkdir()
            chain = [(root / "0033_x.sql", "1" * 64), (root / "e0034_00_x.sql", "2" * 64)]
            for path, _ in chain:
                path.write_text(f"-- {path.name}\n")
            plan = dict(archive_root=str(root), archive_sha256=DIGEST, recipient_pem=str(root / "cert"),
                        recipient_sha256=sha256(b"certificate").hexdigest(), recovery_key=str(root / "key"),
                        revision="1" * 40)
            calls = []

            def command(*args, **kwargs):
                calls.append(args)
                data = (kwargs.get("data") or b"").decode()
                if args[1] == "run":
                    return CONTAINER.encode()
                if args[1] == "ps":
                    return CONTAINER.encode() if not any(c[1] == "rm" for c in calls) else b""
                if args[1] == "inspect":
                    return NONCE.encode()
                if args[1] == "rm":
                    if fail == "cleanup":
                        raise subprocess.CalledProcessError(1, args)
                    return b""
                if args[1] == "exec" and args[3] == "cat":
                    return b"postgres"
                if args[1] == "exec" and args[4] == "pg_restore":
                    return b""
                if data.startswith("-- e0034") and fail == "migration":
                    raise subprocess.CalledProcessError(3, args)
                if data == "SELECT 1;":
                    return b"1"
                if "to_regclass('beta.journal_grant_abort')" in data:
                    return b"f" if fail == "schema" else b"t"
                if data.startswith("SELECT count(*) FILTER (WHERE enabled)"):
                    return b"0|1"
                if "information_schema.columns" in data:
                    return COLUMNS.encode()
                if "UNION ALL" in data:
                    if getattr(command, "migrated", False) and fail == "changed":
                        return BEFORE.replace("occurrence|3|", "occurrence|2|").encode()
                    return BEFORE.encode()
                if data.startswith("-- e0034"):
                    command.migrated = True
                if "generation<>1" in data or "NOT convalidated" in data:
                    return b"0"
                if "has_function_privilege" in data:
                    return b"f" if fail == "router" else b"t"
                return b""

            replacements = {
                "command": command, "remaining": Mock(return_value=180), "Scratch": Mock(),
                "_ciphertext": Mock(return_value=DIGEST + ".cms"), "_open_file": Mock(),
                "protected": Mock(return_value=b"certificate"), "decrypt": Mock(),
                "TemporaryDirectory": lambda **kwargs: real_tmp(dir=temp), "private_root": Mock(),
            }
            rehearse = RUNNER["rehearse"]
            with patch.dict(rehearse.__globals__, replacements), patch("secrets.token_hex", return_value=NONCE), \
                    patch("os.fdopen", side_effect=lambda *a, **k: open(root / "0033_x.sql", "rb")):
                outcome = None
                try:
                    outcome = rehearse(plan, chain, output, b"invented")
                except (ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
                    outcome = exc
            record = output / "rehearsal.json"
            evidence = json.loads(record.read_text()) if record.exists() else None
            removed = any(args[1] == "rm" and args[-1] == CONTAINER for args in calls)
            psql = [args for args in calls if args[1] == "exec" and args[4:5] == ("psql",)]
            return outcome, evidence, removed, psql

    def test_success_records_every_pinned_file_and_unchanged_rows(self):
        outcome, evidence, removed, _ = self.run_rehearsal()
        self.assertIsInstance(outcome, dict)
        self.assertTrue(removed)
        self.assertEqual([name for name, _ in evidence["applied"]], ["0033_x.sql", "e0034_00_x.sql"])
        self.assertEqual((evidence["tables"], evidence["rows"], evidence["changed_tables"]), (53, 55, []))
        self.assertTrue(evidence["router_interface"])

    def test_every_failure_removes_the_scratch_and_never_passes(self):
        for fail, error in (("schema", ValueError), ("migration", RuntimeError), ("changed", ValueError),
                            ("router", ValueError), ("cleanup", subprocess.CalledProcessError)):
            with self.subTest(fail=fail):
                outcome, evidence, removed, _ = self.run_rehearsal(fail)
                self.assertIsInstance(outcome, error)
                self.assertTrue(removed)
                if fail == "changed":
                    self.assertEqual(evidence["changed_tables"], ["occurrence"])
                if fail in ("schema", "migration", "cleanup"):
                    self.assertIsNone(evidence)

    def test_migration_failure_names_the_file_and_stops_the_chain(self):
        outcome, evidence, _, psql = self.run_rehearsal("migration")
        self.assertIn("e0034_00_x.sql", str(outcome))
        self.assertIsNone(evidence)
        self.assertFalse(any("generation<>1" in str(args) for args in psql))

    def test_the_scratch_is_networkless_tmpfs_with_a_readonly_bootstrap(self):
        source = (ROOT / "scripts/rehearse-release-migration.py").read_text()
        run = source[source.index('"docker", "run"'):source.index("Scratch(container, nonce)")]
        for flag in ('"--network", "none"', '"--pull", "never"', '"/var/lib/postgresql/data"',
                     "dst=/run/restore-bootstrap,readonly", "PG,"):
            self.assertIn(flag, run)
        self.assertNotIn("-p", run.split())
        code = source.split('"""', 2)[2]
        for forbidden in (r"personal-db", r"dincharya-personal", r"\.sig\b", r"signing", r"--publish|\"-p\""):
            self.assertIsNone(re.search(forbidden, code), forbidden)


if __name__ == "__main__":
    unittest.main()
