"""Offline contract of the schema-0032 capture and release migration rehearsal runner, with invented data only."""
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
TABLES = [f"t{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(52)] + ["occurrence"]
COLUMNS = {table: ["id", "body"] for table in TABLES}
PRINTS = {table: [3 if table == "occurrence" else 1, "f" * 64] for table in TABLES}
SEQUENCES = {"occurrence_id_seq": "3", "attempt_id_seq": "not called"}
SEQUENCES_TEXT = "\n".join(f"{k}|{v}" for k, v in SEQUENCES.items())


def columns_text(columns=COLUMNS):
    return "\n".join(f"{t} {' '.join(c)}" for t, c in columns.items())


def prints_text(prints):
    return "\n".join(f"{t}|{n}|{d}" for t, (n, d) in prints.items())


class FakeDocker:
    """Minimal daemon: one scratch container whose removal can fail; psql answers by statement."""

    def __init__(self, fail=None, prints_after=None):
        self.fail, self.calls, self.live, self.sent = fail, [], set(), []
        self.prints_after = prints_after or PRINTS
        self.migrated = False
        self.rm_failures = 2 if fail == "flaky-rm" else (99 if fail == "cleanup" else 0)

    def __call__(self, *args, **kwargs):
        self.calls.append(args)
        data = kwargs.get("data") or b""
        if args[1] == "run":
            self.live.add(CONTAINER)
            return CONTAINER.encode()
        if args[1] == "ps":
            if self.fail == "lookup" and not getattr(self, "lookup_failed", False):
                self.lookup_failed = True
                raise subprocess.TimeoutExpired(args, 120)
            return " ".join(sorted(self.live)).encode()
        if args[1] == "inspect":
            return NONCE.encode()
        if args[1] == "rm":
            if self.rm_failures:
                self.rm_failures -= 1
                raise subprocess.CalledProcessError(1, args)
            self.live.discard(args[-1])
            return b""
        if args[1] == "exec" and args[3] == "cat":
            return b"postgres"
        if args[1] == "exec" and args[4] == "pg_restore":
            return b""
        text = data.decode()
        self.sent.append(text)
        if text.startswith("-- migration"):
            if "fail" in text and self.fail == "migration":
                raise subprocess.CalledProcessError(3, args)
            self.migrated = True
            return b""
        if text == "SELECT 1;":
            return b"1"
        if "journal_grant_abort" in text:
            return b"f" if self.fail == "schema" else b"t"
        if "rolcanlogin" in text:
            return b"t"
        if "pg_sequences" in text:
            return SEQUENCES_TEXT.encode()
        if "information_schema.columns" in text:
            return columns_text().encode()
        if "UNION ALL" in text:
            return prints_text(self.prints_after if self.migrated else PRINTS).encode()
        if "generation<>1" in text or "NOT convalidated" in text:
            return b"0"
        if "personal_gateway" in text:
            return b"f" if self.fail == "router" else b"t"
        return b""


class ReleaseChainTests(unittest.TestCase):
    def test_chain_is_0033_then_e0034_then_e0035_with_the_exact_pinned_bytes(self):
        chain = RUNNER["release_chain"](ROOT)
        names = [name for name, _, _ in chain]
        self.assertEqual(len(names), 21)
        self.assertTrue(names[0].startswith("0033_"))
        self.assertEqual([n[:8] for n in names[1:]],
                         [f"e0034_{n:02d}" for n in range(10)] + [f"e0035_{n:02d}" for n in range(10)])
        manifest = (ROOT / "docs/daily-release.sha256").read_text()
        for name, digest, data in chain:
            self.assertEqual(sha256(data).hexdigest(), digest)
            self.assertIn(f"{digest}  ", manifest)
            self.assertIn(name, manifest)

    def test_a_changed_migration_is_refused_before_any_container(self):
        with TemporaryDirectory() as temp:
            copy = Path(temp) / "src"
            shutil.copytree(ROOT / "database", copy / "database")
            target = next((copy / "database/experimental/unified").glob("e0035_04_*.sql"))
            target.write_text(target.read_text() + "\n-- changed\n")
            with self.assertRaisesRegex(ValueError, "pinned release migration"):
                RUNNER["release_chain"](copy)

    def test_router_probe_is_the_live_attachment_predicate_under_the_gateway(self):
        source = (ROOT / "dincharya/daily_live.py").read_text()
        body = source[source.index("def configure_conflict_router"):source.index("from dincharya.conflict_action_routing")]
        self.assertEqual(tuple(re.findall(r"to_regprocedure\('([^']+)'\)", body)), RUNNER["ROUTER_FUNCTIONS"])
        probe = RUNNER["router_sql"]()
        self.assertTrue(probe.startswith("SET SESSION AUTHORIZATION personal_gateway;"))
        for function in RUNNER["ROUTER_FUNCTIONS"]:
            self.assertIn(f"to_regprocedure('{function}') IS NOT NULL", probe)
        checked = set(re.findall(r"has_function_privilege\(\s*(?:'[^']*'\s*,\s*)?'([^']+)'\s*,\s*'EXECUTE'\s*\)", probe))
        self.assertEqual(checked, set(RUNNER["GATEWAY_ENTRY_POINTS"]))
        self.assertEqual(probe.count("has_function_privilege("), len(checked))
        self.assertNotIn("initial_lunar_plan", " ".join(RUNNER["GATEWAY_ENTRY_POINTS"]))
        revoked = (ROOT / "database/experimental/unified").glob("e0035_08_*.sql")
        self.assertIn("initial_lunar_plan", next(revoked).read_text())

    def test_fingerprint_uses_only_the_given_columns_with_fixed_output_settings(self):
        query = RUNNER["fingerprint_sql"]({"occurrence": ["id", "starts"]})
        self.assertIn('ROW("id","starts")', query)
        self.assertNotIn("generation", query)
        for setting in ("TIME ZONE 'UTC'", "DateStyle", "extra_float_digits", "bytea_output"):
            self.assertIn(setting, RUNNER["SETTINGS"])
        for bad in ({"occ;drop": ["id"]}, {"occurrence": ['id"x']}, {"occurrence": []}, {}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                RUNNER["fingerprint_sql"](bad)


class CaptureTests(unittest.TestCase):
    def run_capture(self, fail=None):
        with TemporaryDirectory() as temp:
            spool = Path(temp)
            spool.chmod(0o700)
            sent = []

            def command(*args, **kwargs):
                data = (kwargs.get("data") or b"").decode()
                sent.append((args, data))
                if args[:2] == ("git", "-C"):
                    return b"1" * 40 if args[3] == "rev-parse" else b""
                if args[1] == "inspect":
                    image, project, service = RUNNER["PERSONAL_DB"]
                    return f"{image} {project} {'app' if fail == 'identity' else service}".encode()
                if args[1] == "ps":
                    return b"db relay app" if fail == "running" else b"db relay"
                if "journal_grant_abort" in data:
                    return b"t"
                if "pg_sequences" in data:
                    return (SEQUENCES_TEXT.replace("|3", "|9") if fail == "sequence" and any(a[0] == "bash" for a, _ in sent)
                            else SEQUENCES_TEXT).encode()
                if "information_schema.columns" in data:
                    return columns_text().encode()
                if "UNION ALL" in data:
                    changed = fail == "moved" and any(a[0] == "bash" for a, _ in sent)
                    return prints_text({**PRINTS, "occurrence": [4, "e" * 64]} if changed else PRINTS).encode()
                return b""

            def backup(*args):
                sent.append((("bash",), ""))
                (spool / (DIGEST + ".cms")).write_bytes(b"x")
                return json.dumps({"ciphertext_sha256": DIGEST}).encode()

            replacements = {"command": command, "backup": backup, "_stopped": Mock(side_effect=PermissionError if fail == "stop" else None),
                            "_ciphertext": Mock(), "private_root": lambda path: path}
            with patch.dict(RUNNER["capture"].__globals__, replacements):
                try:
                    outcome = RUNNER["capture"](CONTAINER, spool, spool / "cert", "d" * 64, spool, ROOT)
                except (ValueError, PermissionError) as exc:
                    outcome = exc
            record = spool / f"{DIGEST}.capture.json"
            evidence = json.loads(record.read_text()) if record.exists() else None
            live = [(args, data) for args, data in sent if args[1:2] == ("exec",)]
            return outcome, evidence, live

    def test_capture_binds_the_new_archive_to_unchanged_live_fingerprints_read_only(self):
        outcome, evidence, live = self.run_capture()
        self.assertEqual(outcome[0], DIGEST)
        self.assertEqual((evidence["archive_sha256"], evidence["fingerprints"], evidence["sequences"]),
                         (DIGEST, PRINTS, SEQUENCES))
        for args, data in live:
            self.assertIn("personal_backup", args)
            self.assertTrue(data.startswith("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;"))
            self.assertTrue(data.rstrip().endswith("ROLLBACK;"))

    def test_capture_refuses_without_stop_on_another_container_while_running_or_if_rows_move(self):
        for fail in ("stop", "identity", "running", "moved", "sequence"):
            with self.subTest(fail=fail):
                outcome, evidence, _ = self.run_capture(fail)
                self.assertIsInstance(outcome, (ValueError, PermissionError))
                self.assertIsNone(evidence)


class PlanTests(unittest.TestCase):
    def plan(self, **changes):
        value = dict(scope="schema-0032 migration rehearsal", revision="1" * 40, host="h", opens=1, expires=7201,
                     operator_root="/o", archive_root="/a", archive_sha256=DIGEST, capture_sha256=DIGEST,
                     recipient_pem="/c", recipient_sha256=DIGEST, recovery_key="/k", recovery_key_sha256=DIGEST,
                     output="/out")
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
            (self.plan(recovery_key_sha256=None), None),
            (self.plan(capture_sha256=None), None),
            (self.plan(expires=7202), None),
            (self.plan(), "0" * 64),
            (json.dumps(json.loads(self.plan()), indent=1).encode(), None),
        ):
            with self.subTest(raw=raw[:40]), self.assertRaisesRegex(ValueError, "owner-approved rehearsal plan"):
                self.read(raw, pin)


class RehearsalTests(unittest.TestCase):
    def run_rehearsal(self, fail=None, prints_after=None, captured=PRINTS, sequences=SEQUENCES):
        real_tmp = TemporaryDirectory
        with real_tmp() as temp:
            root = Path(temp)
            output = root / "output"
            output.mkdir()
            chain = [("0033_x.sql", "1" * 64, b"-- migration 0033\n"),
                     ("e0034_00_x.sql", "2" * 64, b"-- migration e0034 fail\n"),
                     ("e0035_00_x.sql", "3" * 64, b"-- migration sentinel\n")]
            capture = canonical(dict(scope="parked schema-0032 capture", archive_sha256=DIGEST,
                                     columns=COLUMNS, fingerprints=captured, sequences=sequences))
            plan = dict(archive_root=str(root), archive_sha256=DIGEST, capture_sha256=sha256(capture).hexdigest(),
                        recipient_pem=str(root / "cert"), recipient_sha256=sha256(b"certificate").hexdigest(),
                        recovery_key=str(root / "key"),
                        recovery_key_sha256=sha256(b"wrong" if fail == "key" else b"recovery").hexdigest(),
                        revision="1" * 40)
            docker = FakeDocker(fail, prints_after)

            def protected(path, limit):
                return {"cert": b"certificate", "key": b"recovery"}.get(Path(path).name, capture)

            decrypt = Mock()
            replacements = {
                "command": docker, "remaining": Mock(return_value=180), "Scratch": Mock(),
                "_ciphertext": Mock(return_value=DIGEST + ".cms"), "_open_file": Mock(),
                "protected": protected, "decrypt": decrypt, "private_root": lambda path: path,
                "TemporaryDirectory": lambda **kwargs: real_tmp(dir=temp),
            }
            rehearse = RUNNER["rehearse"]
            with patch.dict(rehearse.__globals__, replacements), patch("secrets.token_hex", return_value=NONCE), \
                    patch("time.sleep"), patch("os.fdopen", side_effect=lambda *a, **k: open(__file__, "rb")):
                try:
                    outcome = rehearse(plan, chain, output, b"invented")
                except (ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
                    outcome = exc
            record = output / "rehearsal.json"
            evidence = json.loads(record.read_text()) if record.exists() else None
            return outcome, evidence, docker, decrypt

    def test_success_applies_the_exact_bytes_unfenced_and_removes_the_scratch(self):
        outcome, evidence, docker, _ = self.run_rehearsal()
        self.assertIsInstance(outcome, dict)
        self.assertEqual(docker.live, set())
        self.assertEqual([m for m in docker.sent if m.startswith("-- migration")],
                         ["-- migration 0033\n", "-- migration e0034 fail\n", "-- migration sentinel\n"])
        self.assertFalse(any("fence_restore" in statement for statement in docker.sent))
        self.assertEqual((evidence["tables"], evidence["rows"], evidence["changed_tables"]), (53, 55, []))
        self.assertEqual([d for _, d in evidence["applied"]],
                         [sha256(b"-- migration 0033\n").hexdigest(), sha256(b"-- migration e0034 fail\n").hexdigest(),
                          sha256(b"-- migration sentinel\n").hexdigest()])
        self.assertTrue(evidence["router_attaches"])

    def test_restored_archive_must_equal_the_capture_before_any_migration(self):
        outcome, evidence, docker, _ = self.run_rehearsal(captured={**PRINTS, "occurrence": [2, "e" * 64]})
        self.assertRegex(str(outcome), "equals the captured parked database")
        self.assertFalse(any(m.startswith("-- migration") for m in docker.sent))
        self.assertIsNone(evidence)
        self.assertEqual(docker.live, set())

    def test_a_failed_migration_stops_the_chain_and_never_passes(self):
        outcome, evidence, docker, _ = self.run_rehearsal("migration")
        self.assertRegex(str(outcome), "e0034_00_x.sql")
        self.assertNotIn("-- migration sentinel\n", docker.sent)
        self.assertIsNone(evidence)
        self.assertEqual(docker.live, set())

    def test_changed_rows_or_a_detached_router_are_recorded_and_fail(self):
        for fail, prints in (("changed", {**PRINTS, "occurrence": [2, "e" * 64]}), ("router", None)):
            with self.subTest(fail=fail):
                outcome, evidence, docker, _ = self.run_rehearsal(fail if fail == "router" else None, prints)
                self.assertIsInstance(outcome, ValueError)
                self.assertEqual(evidence["changed_tables"], ["occurrence"] if fail == "changed" else [])
                self.assertEqual(docker.live, set())

    def test_wrong_recovery_key_or_schema_refuses_without_decrypting_or_leaving_a_scratch(self):
        outcome, _, docker, decrypt = self.run_rehearsal("key")
        self.assertRegex(str(outcome), "approved recovery key")
        decrypt.assert_not_called()
        outcome, _, docker, _ = self.run_rehearsal("schema")
        self.assertRegex(str(outcome), "schema 0032")
        self.assertEqual(docker.live, set())

    def test_cleanup_retries_until_absent_and_reports_a_residual_container(self):
        outcome, evidence, docker, _ = self.run_rehearsal("flaky-rm")
        self.assertIsInstance(outcome, dict)
        self.assertEqual(docker.live, set())
        outcome, evidence, docker, _ = self.run_rehearsal("cleanup")
        self.assertRegex(str(outcome), f"scratch cleanup incomplete: m2-rehearsal-{NONCE} {CONTAINER}")
        self.assertIsNone(evidence)

    def test_the_scratch_is_named_networkless_tmpfs_with_a_readonly_bootstrap(self):
        source = (ROOT / "scripts/rehearse-release-migration.py").read_text()
        run = source[source.index('"docker", "run"'):source.index("Scratch(container, nonce)")]
        for flag in ('"--name", name', '"--network", "none"', '"--pull", "never"', '"/var/lib/postgresql/data"',
                     "dst=/run/restore-bootstrap,readonly", "PG,"):
            self.assertIn(flag, run)
        code = source.split('"""', 2)[2]
        for forbidden in (r"\.sig\b", r"signing", r"--publish|\"-p\"", r"fence_restore\(\)"):
            self.assertIsNone(re.search(forbidden, code), forbidden)


class CorrectionCycleTwoTests(unittest.TestCase):
    def test_restored_sequence_positions_must_equal_the_capture(self):
        outcome, evidence, docker, _ = RehearsalTests().run_rehearsal(sequences={**SEQUENCES, "occurrence_id_seq": "1"})
        self.assertRegex(str(outcome), "equals the captured parked database")
        self.assertFalse(any(m.startswith("-- migration") for m in docker.sent))
        self.assertEqual(docker.live, set())

    def test_fingerprint_order_is_collation_independent(self):
        self.assertIn('ORDER BY r COLLATE "C"', RUNNER["fingerprint_sql"]({"occurrence": ["id"]}))

    def test_a_failed_cleanup_lookup_is_retried_until_the_scratch_is_gone(self):
        outcome, _, docker, _ = RehearsalTests().run_rehearsal("lookup")
        self.assertIsInstance(outcome, dict)
        self.assertEqual(docker.live, set())

    def test_a_timed_out_backup_is_stopped_and_its_plaintext_staging_removed(self):
        with TemporaryDirectory() as temp:
            staging = Path(temp)
            (staging / "dincharya-daily.old").mkdir()
            signals = []

            class Hung:
                pid = 4242

                def __init__(self, *args, **kwargs):
                    self.done = False
                    self.kwargs = kwargs
                    (staging / "dincharya-daily.new").mkdir()
                    (staging / "dincharya-daily.new/dump").write_bytes(b"plaintext")

                def communicate(self, timeout):
                    raise subprocess.TimeoutExpired("daily-backup.sh", timeout)

                def poll(self):
                    return 0 if self.done else None

                def wait(self, timeout):
                    if signals and signals[-1] == RUNNER["signal"].SIGTERM:
                        self.done = True
                        return 0
                    raise subprocess.TimeoutExpired("daily-backup.sh", timeout)

            with patch.dict(RUNNER["backup"].__globals__, {"STAGING": staging}), \
                    patch("subprocess.Popen", Hung), patch("os.killpg", lambda pid, sig: signals.append(sig)):
                with self.assertRaises(subprocess.TimeoutExpired):
                    RUNNER["backup"](ROOT, CONTAINER, "/spool", "/cert", "d" * 64)
            self.assertEqual(signals, [RUNNER["signal"].SIGTERM])
            self.assertEqual(sorted(p.name for p in staging.iterdir()), ["dincharya-daily.old"])


if __name__ == "__main__":
    unittest.main()
