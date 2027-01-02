"""Offline contract of the schema-0032 capture and release migration rehearsal runner, with invented data only."""
from hashlib import sha256
import json
from pathlib import Path
import os
import re
import runpy
import shutil
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from dincharya.authority_journal import canonical

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    RUNNER = runpy.run_path(str(ROOT / "scripts/rehearse-release-migration.py"))
    VERIFY = runpy.run_path(str(ROOT / "scripts/rem01_rollback_verify.py"))
EPOCH = "00000000-0000-0000-0000-000000000001"
HEAD = {"authority_epoch": EPOCH, "sequence": 7, "stream_id": "s"}
RAW_HEAD = "9" * 64
HISTORY = "e" * 64
CONTAINER, NONCE, DIGEST = "b" * 64, "c" * 24, "a" * 64
TABLES = [f"t{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(52)] + ["occurrence"]
COLUMNS = {table: ["id", "body"] for table in TABLES}
PRINTS = {table: [3 if table == "occurrence" else 1, "f" * 64] for table in TABLES}
SEQUENCES = {"occurrence_id_seq": "3", "attempt_id_seq": "not called"}
BASELINE = {"history_sha256": "e" * 64, "epoch": "x", "cursor": 3}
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
        if "cutover_baseline" in text:
            return json.dumps({"history_sha256": "0" * 64 if self.fail == "history" else HISTORY}).encode()
        if "journal_grant_abort" in text or "to_regclass('beta.override_offer')" in text:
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

    def test_the_e0035_stage_applies_exactly_the_files_the_installed_release_lacks(self):
        from tools.uat.isolated.environment import migration_phases
        chain = RUNNER["current_chain"](ROOT)
        self.assertEqual([name[:8] for name, _, _ in chain], ["e0036_00", "e0036_01", "e0037_00"])
        self.assertTrue(all(sha256(data).hexdigest() == digest for _, digest, data in chain))
        everything = [Path(path).name for _, files in migration_phases(ROOT, final_schema=True) for path, _ in files]
        self.assertEqual(everything[-24:], [name for name, _, _ in RUNNER["release_chain"](ROOT) + chain])

    def test_each_plan_scope_selects_one_stage_and_stages_never_share_a_starting_schema(self):
        first, second, third, fourth, fifth, sixth, seventh, eighth, ninth, tenth, eleventh, twelfth, direct, actions = RUNNER["STAGES"]
        scopes = [first.rehearsal, first.migration, second.rehearsal, second.migration, third.rehearsal, third.migration, fourth.rehearsal,
                  fourth.migration, fifth.rehearsal, fifth.migration, sixth.rehearsal, sixth.migration, seventh.rehearsal, seventh.migration,
                  eighth.rehearsal, eighth.migration, ninth.rehearsal, ninth.migration, tenth.rehearsal, tenth.migration,
                  eleventh.rehearsal, eleventh.migration, twelfth.rehearsal, twelfth.migration,
                  direct.rehearsal, direct.migration, actions.rehearsal, actions.migration]
        self.assertEqual(len(set(scopes)), 28)
        self.assertEqual([RUNNER["stage_of"]({"scope": s}) for s in scopes], [first, first, second, second, third, third, fourth, fourth,
                                                                               fifth, fifth, sixth, sixth, seventh, seventh, eighth, eighth, ninth, ninth,
                                                                               tenth, tenth, eleventh, eleventh, twelfth, twelfth, direct, direct, actions, actions])
        self.assertIn("beta.poll_receipt') IS  NULL", eleventh.schema)
        self.assertIn("beta.poll_receipt') IS NOT NULL", eleventh.result)
        self.assertEqual([name[:8] for name, _, _ in eleventh.chain(ROOT)], ["e0048_00"])
        for name in ("beta.reading()", "beta.reader_scope()", "beta.calendar(bigint,bigint,date,date)"):
            self.assertIn(f"{name}') IS  NULL", twelfth.schema)
            self.assertIn(f"{name}') IS NOT NULL", twelfth.result)
        self.assertTrue(twelfth.schema.startswith(eleventh.result.rstrip(";")))
        self.assertEqual([name[:8] for name, _, _ in twelfth.chain(ROOT)], ["e0049_00"])
        # Milestone 10 reaches M11 in one step that equals both, and ends at the same schema.
        self.assertEqual(direct.chain(ROOT), eleventh.chain(ROOT) + twelfth.chain(ROOT))
        self.assertEqual(direct.result, twelfth.result)
        self.assertTrue(direct.schema.startswith(tenth.result.rstrip(";")))
        for name in ("beta.poll_receipt", "beta.calendar(bigint,bigint,date,date)"):
            self.assertIn(f"{name}') IS  NULL", direct.schema)
        self.assertEqual(len({stage.schema for stage in RUNNER["STAGES"]}), 14)
        self.assertTrue(actions.schema.startswith(direct.result.rstrip(";")))
        for name in ("beta.app_action", "beta.app_card", "beta.app_submit(bigint,bigint,uuid,text,jsonb,integer)",
                     "beta.phone_choice", "beta.phone_receipt", "beta.phone_feed(bigint,bigint,uuid)"):
            self.assertIn(f"{name}') IS  NULL", actions.schema)
            self.assertIn(f"{name}') IS NOT NULL", actions.result)
        for table in ("beta.phone_choice", "beta.phone_receipt"):
            self.assertIn(f"count(*) FROM {table}", actions.defaults)
        folder = ROOT / "database/experimental/m12"
        self.assertEqual([name for name, _, _ in actions.chain(ROOT)], sorted(path.name for path in folder.glob("*.sql")))      # no file without its line
        for name in ("adhyayan.card", "adhyayan.card_attempt", "beta.yesterday(bigint,bigint)", "beta.routine_step_list"):
            self.assertIn(f"{name}') IS  NULL", tenth.schema)
            self.assertIn(f"{name}') IS NOT NULL", tenth.result)
        self.assertEqual([name[:8] for name, _, _ in tenth.chain(ROOT)], ["e0045_00", "e0045_01", "e0046_00", "e0047_00"])
        self.assertIn("beta.reflection_question') IS  NULL", ninth.schema)
        self.assertIn("beta.reflection_question') IS NOT NULL", ninth.result)
        self.assertEqual([name[:8] for name, _, _ in ninth.chain(ROOT)], ["e0044_00"])
        self.assertIn("beta.bill') IS  NULL", eighth.schema)
        self.assertIn("beta.bill') IS NOT NULL", eighth.result)
        self.assertEqual([name[:8] for name, _, _ in eighth.chain(ROOT)], ["e0043_00"])
        self.assertIn("beta.routine') IS  NULL", seventh.schema)
        self.assertIn("beta.routine') IS NOT NULL", seventh.result)
        self.assertEqual([name[:8] for name, _, _ in seventh.chain(ROOT)], ["e0042_00"])
        self.assertIn("beta.trouble') IS  NULL", sixth.schema)
        self.assertIn("beta.trouble') IS NOT NULL", sixth.result)
        self.assertEqual([name[:8] for name, _, _ in sixth.chain(ROOT)], ["e0041_00"])
        self.assertIn("beta.daily_notice') IS  NULL", fifth.schema)
        self.assertIn("beta.daily_notice') IS NOT NULL", fifth.result)
        self.assertEqual([name[:8] for name, _, _ in fifth.chain(ROOT)], ["e0040_00"])
        self.assertIn("beta.lunar_continuation') IS  NULL", fourth.schema)
        self.assertIn("beta.lunar_continuation') IS NOT NULL", fourth.result)
        self.assertEqual([name[:8] for name, _, _ in fourth.chain(ROOT)], ["e0039_00", "e0039_01", "e0039_02", "e0039_03"])
        self.assertIn("adhyayan.goal') IS  NULL", third.schema)
        self.assertIn("adhyayan.goal') IS NOT NULL", third.result)
        self.assertEqual([name[:8] for name, _, _ in third.chain(ROOT)], ["e0038_00", "e0038_01", "e0038_02"])
        self.assertEqual(second.capture, RUNNER["SCOPE_RELEASE"])
        for name in ("gregorian_occurrence_edit", "gregorian_dates", "lunar_window_first"):
            self.assertRegex(second.schema, name + r"[^ ]* IS  NULL")
            self.assertRegex(second.result, name + r"[^ ]* IS NOT NULL")
        self.assertNotIn("generation", second.defaults)  # a live release has later generations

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


class ParkedFormatTests(unittest.TestCase):
    def test_docker_ps_format_uses_label_function(self):
        image, project, service = RUNNER["PERSONAL_DB"]
        sent = []

        def command(*args, **kwargs):
            sent.append(args)
            return f"{image} {project} {service}".encode() if args[1] == "inspect" else b"db\nrelay"

        with patch.dict(RUNNER["parked_container"].__globals__, {"command": command}):
            RUNNER["parked_container"](CONTAINER)
        ps = [a for a in sent if a[1] == "ps"]
        self.assertEqual(len(ps), 1)
        self.assertEqual(ps[0][ps[0].index("--format") + 1], '{{.Label "com.docker.compose.service"}}')
        self.assertNotIn("index .Labels", (ROOT / "scripts/rehearse-release-migration.py").read_text())


class CaptureTests(unittest.TestCase):
    def baseline(self):
        return {"database": VERIFY["DB"], "database_oid": "1", "system": "100", "epoch": EPOCH, "owner": "o",
                "bot": "b", "prior_digest": "p", "cursor": 3, "history_sha256": "e" * 64}

    def run_capture(self, fail=None, schema="0032", partial=False, stage=0, complete=None):
        with TemporaryDirectory() as temp:
            spool = Path(temp)
            spool.chmod(0o700)
            sent = []
            state = {"tip": dict(HEAD), "epoch": EPOCH}

            def sealed():
                return any(a[0] == "bash" for a, _ in sent)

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
                if "server_version_num" in data:
                    return b"t"
                if "state='sending'" in data:
                    return b"f" if fail == "sending" else b"t"
                if "cutover_baseline" in data:
                    return json.dumps({**self.baseline(), "epoch": "00000000-0000-0000-0000-0000000000ff"
                                       if fail == "baseline-epoch" else EPOCH}).encode()
                if "pg_tables" in data:
                    return "\n".join(TABLES).encode()
                if "jsonb_object_agg" in data:
                    return json.dumps({t: PRINTS[t] for t in TABLES}).encode()
                if "journal_intent" in data:
                    return f"{state['epoch']}|{RAW_HEAD}".encode()
                if "to_regclass('beta.cutover_release')" in data or "to_regclass('beta.journal_grant_abort')" in data:
                    return b"f"
                if "pg_sequences" in data:
                    return (SEQUENCES_TEXT.replace("|3", "|9") if fail == "sequence" and sealed()
                            else SEQUENCES_TEXT).encode()
                if "information_schema.columns" in data:
                    return columns_text().encode()
                if "UNION ALL" in data:
                    changed = fail == "moved" and sealed()
                    return prints_text({**PRINTS, "occurrence": [4, "e" * 64]} if changed else PRINTS).encode()
                return b""

            def backup(*args):
                sent.append((("bash",), ""))
                (spool / (DIGEST + ".cms")).write_bytes(b"x")
                if fail == "journal":
                    state["tip"] = {**HEAD, "sequence": 8}
                return json.dumps({"ciphertext_sha256": DIGEST}).encode()

            def manifest(root, key):
                self.assertEqual(len(key), 32)
                return {"head": {**state["tip"], "sequence": 99} if fail == "tip" else state["tip"],
                        "scrubbed_ns": 1}, None

            pins = [[n, sha256(d).hexdigest()] for n, d in CHAIN]
            migration = canonical(dict(scope=RUNNER["STAGES"][stage].migration, changed_tables=[], defaults_violations=0,
                                       unvalidated_constraints=0, router_attaches=True,
                                       applied=pins[:-1] if partial else pins,
                                       **({} if complete is None else {"schema_complete": complete})))
            self.migration_sha256 = sha256(migration).hexdigest()
            stages = tuple(s._replace(chain=lambda _: [(n, sha256(d).hexdigest(), d) for n, d in CHAIN])
                           for s in RUNNER["STAGES"])
            replacements = {"command": command, "backup": backup, "STAGES": stages,
                            "protected": lambda path, limit: migration,
                            "_stopped": Mock(side_effect=PermissionError if fail == "stop" else None),
                            "_ciphertext": Mock(), "private_root": lambda path: path,
                            "private_bytes": lambda root, name, limit: b"k" * 32,
                            "_read_manifest": manifest, "_read_json": lambda root, name: state["tip"]}
            with patch.dict(RUNNER["capture"].__globals__, replacements):
                if fail == "epoch":
                    state["epoch"] = "00000000-0000-0000-0000-0000000000aa"
                try:
                    outcome = RUNNER["capture"](CONTAINER, spool, spool / "cert", "d" * 64, spool, ROOT,
                                                spool / "journal", spool / "tip", spool / "custody", schema,
                                                spool / "migration.json" if schema == "release" else None)
                except (ValueError, PermissionError) as exc:
                    outcome = exc
            record = spool / f"{DIGEST}.capture.json"
            evidence = json.loads(record.read_text()) if record.exists() else None
            rollback = spool / f"{DIGEST}.rollback-capture.json"
            legacy = rollback.read_bytes() if rollback.exists() else None
            live = [(args, data) for args, data in sent if args[1:2] == ("exec",)]
            return outcome, evidence, live, legacy

    def test_capture_binds_the_new_archive_to_unchanged_live_fingerprints_read_only(self):
        outcome, evidence, live, _ = self.run_capture()
        self.assertEqual(outcome[0], DIGEST)
        self.assertEqual((evidence["archive_sha256"], evidence["fingerprints"], evidence["sequences"]),
                         (DIGEST, PRINTS, SEQUENCES))
        for args, data in live:
            self.assertIn("personal_backup", args)
            self.assertTrue(data.startswith("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL TIME ZONE 'UTC';"))
            self.assertTrue(data.rstrip().endswith("ROLLBACK;"))

    def test_legacy_rollback_record_has_exactly_the_verifier_fields_and_equalities(self):
        outcome, _, _, legacy = self.run_capture()
        self.assertEqual(outcome[3], sha256(legacy).hexdigest())
        cap = json.loads(legacy)
        self.assertEqual(canonical(cap), legacy)
        self.assertEqual(set(cap), {"artifact", "schema", "baseline", "tables", "journal_head", "epoch", "database_head"})
        self.assertEqual((cap["artifact"], cap["schema"], cap["journal_head"], cap["epoch"], cap["database_head"]),
                         (DIGEST + ".cms", 32, HEAD, EPOCH, RAW_HEAD))
        self.assertEqual(cap["baseline"], self.baseline())
        self.assertEqual(set(cap["tables"]), set(TABLES))
        self.assertEqual(cap["epoch"], cap["baseline"]["epoch"])
        self.assertEqual(cap["journal_head"]["authority_epoch"], cap["epoch"])

    def test_the_legacy_record_satisfies_the_unchanged_verifier_for_a_faithful_restore(self):
        _, _, _, legacy = self.run_capture()
        cap = json.loads(legacy)
        restored = {**cap["baseline"], "system": "200", "database_oid": "2"}

        def query(statement):
            if "pg_control_system" in statement:
                return "200"
            if "server_version_num" in statement:
                return "t"
            if "SET LOCAL SESSION AUTHORIZATION personal_backup" in statement:
                return json.dumps(restored)
            if "jsonb_build_array(count(*)" in statement:
                return json.dumps(cap["tables"])
            if "tablename FROM pg_tables" in statement:
                return "\n".join(cap["tables"])
            if "journal_intent" in statement:
                return f"{EPOCH}|{RAW_HEAD}"
            if "to_regclass('beta.cutover_release')" in statement or "to_regclass('beta.journal_grant_abort')" in statement:
                return "f"
            return "t"  # PG17 catalog and NOLOGIN roles, no sending slot

        scratch = object.__new__(VERIFY["Scratch"])
        with patch.object(scratch, "query", side_effect=query):
            before = VERIFY["observe"](scratch, cap, "before")
        self.assertEqual(before, {"cluster": "200", "tables_verified": len(TABLES)})
        bind = {"archive_sha256": DIGEST, "capture_sha256": sha256(legacy).hexdigest(), "container": CONTAINER,
                "nonce": NONCE}
        after = {"cluster": "200", "fenced_epoch": "00000000-0000-0000-0000-0000000000cc",
                 "unchanged_tables": len(set(cap["tables"]) - VERIFY["FENCE_TABLES"])}
        payload, _ = VERIFY["unsigned_handoff"](
            cap, {"binding": bind, "phase": "before", "observation": before},
            {"binding": dict(bind), "phase": "after", "observation": after}, "1" * 40)
        self.assertEqual(json.loads(payload)["database_head_sha256"], RAW_HEAD)

    def test_capture_refuses_without_stop_on_another_container_while_running_or_if_rows_move(self):
        for fail in ("stop", "identity", "running", "moved", "sequence"):
            with self.subTest(fail=fail):
                outcome, evidence, _, legacy = self.run_capture(fail)
                self.assertIsInstance(outcome, (ValueError, PermissionError))
                self.assertIsNone(evidence)
                self.assertIsNone(legacy)

    def test_release_capture_records_the_baseline_and_writes_no_legacy_record(self):
        outcome, evidence, _, legacy = self.run_capture(schema="release")
        self.assertEqual((outcome[3], legacy), (None, None))
        self.assertEqual(evidence["scope"], "parked release capture")
        self.assertEqual(evidence["baseline"], self.baseline())
        self.assertEqual(evidence["migration_sha256"], self.migration_sha256)
        _, evidence, _, _ = self.run_capture()
        self.assertEqual(evidence["baseline"], self.baseline())
        self.assertNotIn("migration_sha256", evidence)

    def test_release_capture_refuses_a_partial_migration_record(self):
        outcome, evidence, live, legacy = self.run_capture(schema="release", partial=True)
        self.assertRegex(str(outcome), "full release chain")
        self.assertEqual((evidence, legacy), (None, None))
        self.assertFalse(any("daily-backup" in str(a) for a, _ in live))

    def test_release_capture_needs_a_complete_schema_and_only_legacy_records_may_omit_it(self):
        for stage, complete, accepted in ((0, None, True), (0, True, True), (0, False, False),
                                          (1, True, True), (1, None, False), (1, False, False)):
            with self.subTest(stage=stage, complete=complete):
                outcome, evidence, _, _ = self.run_capture(schema="release", stage=stage, complete=complete)
                self.assertEqual(evidence is not None, accepted)
                if not accepted:
                    self.assertRegex(str(outcome), "full release chain")

    def test_the_release_probe_requires_the_last_chain_file_objects(self):
        for name in ("occurrence_dismissal", "occurrence_dismissal_prompt"):
            self.assertIn(f"to_regclass('beta.{name}') IS NOT NULL", RUNNER["SCHEMA_RELEASE"])

    def test_capture_refuses_a_sending_slot_before_any_backup(self):
        outcome, evidence, live, legacy = self.run_capture("sending")
        self.assertRegex(str(outcome), "in flight")
        self.assertFalse(any("daily-backup" in str(a) for a, _ in live))
        self.assertEqual((evidence, legacy), (None, None))

    def test_capture_refuses_a_tip_epoch_or_journal_that_disagrees(self):
        for fail, reason in (("tip", "equals the retained tip"), ("epoch", "agree"), ("baseline-epoch", "agree"),
                             ("journal", "changed during the archive")):
            with self.subTest(fail=fail):
                outcome, evidence, _, legacy = self.run_capture(fail)
                self.assertRegex(str(outcome), reason)
                self.assertEqual((evidence, legacy), (None, None))

    def test_a_denied_sequence_privilege_is_refused(self):
        def sql(statement):
            if "pg_sequences" in statement:
                return "occurrence_id_seq|denied"
            return columns_text() if "information_schema.columns" in statement else ""
        with self.assertRaisesRegex(ValueError, "readable beta sequence positions"):
            RUNNER["inventory"](sql)

    def test_gateway_execute_set_is_pinned_to_the_migration(self):
        text = "\n".join(path.read_text() for pattern in ("database/experimental/unified/*.sql",
                                                         "database/experimental/stage1/migration/*.sql")
                         for path in sorted(ROOT.glob(pattern)))
        granted = set()
        for statement in re.findall(r"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+(.*?)\s+TO\s+personal_gateway\s*;", text, re.S):
            granted |= set(re.findall(r"beta\.\w+\([^)]*\)", statement))
        self.assertTrue(set(RUNNER["GATEWAY_ENTRY_POINTS"]) <= granted)
        self.assertNotIn("beta.initial_lunar_plan(beta.proposal)", granted)
        self.assertEqual(len(RUNNER["GATEWAY_ENTRY_POINTS"]), 4)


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
    def run_rehearsal(self, fail=None, prints_after=None, captured=PRINTS, sequences=SEQUENCES, verify=False):
        real_tmp = TemporaryDirectory
        with real_tmp() as temp:
            root = Path(temp)
            output = root / "output"
            output.mkdir()
            chain = [("0033_x.sql", "1" * 64, b"-- migration 0033\n"),
                     ("e0034_00_x.sql", "2" * 64, b"-- migration e0034 fail\n"),
                     ("e0035_00_x.sql", "3" * 64, b"-- migration sentinel\n")]
            capture = canonical(dict(scope="parked release capture" if verify else "parked schema-0032 capture",
                                     archive_sha256=DIGEST, columns=COLUMNS, fingerprints=captured, sequences=sequences,
                                     baseline={"history_sha256": HISTORY}))
            plan = dict(archive_root=str(root), archive_sha256=DIGEST, capture_sha256=sha256(capture).hexdigest(),
                        recipient_pem=str(root / "cert"), recipient_sha256=sha256(b"certificate").hexdigest(),
                        recovery_key=str(root / "key"),
                        recovery_key_sha256=sha256(b"wrong" if fail == "key" else b"recovery").hexdigest(),
                        revision="1" * 40, scope=RUNNER["SCOPE"])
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
            rehearse = (lambda p, c, o, k: RUNNER["verify_restore"](p, o, k)) if verify else RUNNER["rehearse"]
            with patch.dict(RUNNER["rehearse"].__globals__, replacements), patch("secrets.token_hex", return_value=NONCE), \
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


CHAIN = [("0033_x.sql", b"-- migration 0033\n"), ("e0034_00_x.sql", b"-- migration e0034 fail\n"),
         ("e0035_00_x.sql", b"-- migration sentinel\n")]


class MigrateTests(unittest.TestCase):
    def run_migration(self, fail=None):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "output"
            output.mkdir()
            chain = [(n, sha256(d).hexdigest(), d) for n, d in CHAIN]
            capture = canonical(dict(scope="parked schema-0032 capture", archive_sha256=DIGEST, container=CONTAINER,
                                     columns=COLUMNS, fingerprints=PRINTS, sequences=SEQUENCES, baseline=BASELINE))
            applied = [[n, sha256(d).hexdigest()] for n, d in CHAIN[:2 if fail == "rehearsal-chain" else 3]]
            rehearsal = canonical(dict(
                scope=RUNNER["SCOPE"], revision="1" * 40, archive_sha256=DIGEST, capture_sha256=sha256(capture).hexdigest(),
                tables=53, rows=55, applied=applied, changed_tables=["occurrence"] if fail == "rehearsal-failed" else [],
                defaults_violations=0, unvalidated_constraints=0, router_attaches=True, schema_complete=True,
                fingerprints_after=PRINTS))
            plan = dict(scope=RUNNER["MIGRATE_SCOPE"], revision="1" * 40, container="c" * 64 if fail == "container" else CONTAINER,
                        archive_root=str(root),
                        archive_sha256=DIGEST, capture_sha256=sha256(capture).hexdigest(),
                        rehearsal=str(root / "rehearsal.json"), rehearsal_sha256=sha256(rehearsal).hexdigest(),
                        operator_root=str(root))
            sent, users, admin_sessions = [], [], []

            def command(*args, **kwargs):
                data = (kwargs.get("data") or b"").decode()
                if args[1] == "inspect":
                    image, project, service = RUNNER["PERSONAL_DB"]
                    return f"{image} {project} {service}".encode()
                if args[1] == "ps":
                    return b"db relay"
                users.append(args[args.index("-U") + 1])
                migrated = sum(m.startswith("-- migration") for m in sent)
                if not data.startswith("BEGIN"):
                    sent.append(data)
                    if "fail" in data and fail == "migration":
                        raise subprocess.CalledProcessError(3, args)
                    return b""
                if "server_version_num" in data:
                    return b"t"
                if "cutover_baseline" in data:
                    return json.dumps({**BASELINE, "cursor": 99} if fail == "baseline" else BASELINE).encode()
                if "pg_stat_activity" in data:
                    admin_sessions.append(users[-1])
                    return b"1" if (fail == "session" or (fail == "session-mid" and migrated)
                                    or (fail == "session-end" and migrated == 3)) else b"0"
                if "pg_locks" in data:
                    return b"0"
                if "pg_sequences" in data:
                    return SEQUENCES_TEXT.encode()
                if "information_schema.columns" in data:
                    return columns_text().encode()
                if "UNION ALL" in data:
                    moved = fail == "drift" or (fail == "changed" and migrated)
                    return prints_text({**PRINTS, "occurrence": [4, "e" * 64]} if moved else PRINTS).encode()
                if "generation<>1" in data or "NOT convalidated" in data:
                    return b"0"
                return b"t"  # router probe

            def protected(path, limit):
                return {"rehearsal.json": rehearsal}.get(Path(path).name, capture)

            replacements = {"command": command, "remaining": Mock(return_value=3000), "protected": protected,
                            "private_root": lambda path: path,
                            "_ciphertext": Mock(side_effect=ValueError("archive missing") if fail == "archive" else None)}
            with patch.dict(RUNNER["migrate"].__globals__, replacements):
                try:
                    outcome = RUNNER["migrate"](plan, chain, output)
                except (ValueError, RuntimeError) as exc:
                    outcome = exc
            read = lambda name: json.loads((output / name).read_text()) if (output / name).exists() else None
            self.admin_sessions = admin_sessions
            return outcome, read("migration.json"), read("migration-progress.json"), sent, users

    def test_success_applies_the_exact_bytes_and_records_the_personal_database(self):
        outcome, record, progress, sent, users = self.run_migration()
        self.assertIsInstance(outcome, dict)
        self.assertEqual([m for m in sent], [d.decode() for _, d in CHAIN])
        self.assertEqual(record["database"], "personal")
        self.assertEqual(record["applied"], progress["applied"])
        self.assertEqual(progress["in_flight"], None)
        self.assertEqual((record["changed_tables"], record["defaults_violations"], record["router_attaches"]), ([], 0, True))
        self.assertEqual(set(record), {"scope", "revision", "archive_sha256", "capture_sha256", "database", "tables", "rows",
                                       "applied", "changed_tables", "defaults_violations", "unvalidated_constraints",
                                       "router_attaches", "schema_complete", "fingerprints_after"})

    def test_refusals_before_any_file_is_applied(self):
        for fail, reason in (("drift", "archive is an exact rollback point"), ("rehearsal-chain", "passed rehearsal"),
                             ("rehearsal-failed", "passed rehearsal"), ("session", "no other client session"),
                             ("archive", "archive missing"), ("container", "captured container"),
                             ("baseline", "live baseline equals")):
            with self.subTest(fail=fail):
                outcome, record, progress, sent, _ = self.run_migration(fail)
                self.assertRegex(str(outcome), reason)
                self.assertEqual((sent, record), ([], None))

    def test_a_mid_chain_failure_stops_and_records_exactly_the_committed_files(self):
        outcome, record, progress, sent, _ = self.run_migration("migration")
        self.assertRegex(str(outcome), "e0034_00_x.sql failed")
        self.assertRegex(str(outcome), "1 earlier files are committed")
        self.assertIn("STOP must stay", str(outcome))
        self.assertNotIn("-- migration sentinel\n", sent)
        self.assertEqual(progress["applied"], [[CHAIN[0][0], sha256(CHAIN[0][1]).hexdigest()]])
        self.assertEqual(progress["in_flight"], [CHAIN[1][0], sha256(CHAIN[1][1]).hexdigest()])
        self.assertIn("UNKNOWN", str(outcome))
        self.assertIn("never retry", str(outcome))
        self.assertIsNone(record)

    def test_a_client_session_appearing_mid_chain_stops_before_the_next_file(self):
        outcome, record, progress, sent, _ = self.run_migration("session-mid")
        self.assertRegex(str(outcome), "e0034_00_x.sql failed or was refused")
        self.assertEqual(sent, [CHAIN[0][1].decode()])
        self.assertEqual(len(progress["applied"]), 1)

    def test_sessions_are_counted_as_postgres_and_once_more_after_the_last_file(self):
        outcome, record, progress, sent, _ = self.run_migration("session-end")
        self.assertRegex(str(outcome), "e0035_00_x.sql failed or was refused")
        self.assertEqual(len(sent), 3)
        self.assertIsNone(record)
        self.assertEqual((progress["in_flight"], len(progress["applied"])), (None, 3))
        self.assertNotIn("UNKNOWN", str(outcome))
        self.assertEqual(set(self.admin_sessions), {"postgres"})

    def test_a_post_migration_fingerprint_change_fails_after_recording(self):
        outcome, record, progress, sent, users = self.run_migration("changed")
        self.assertIsInstance(outcome, ValueError)
        self.assertEqual(record["changed_tables"], ["occurrence"])
        self.assertEqual(len(progress["applied"]), 3)

    def test_pre_checks_use_the_backup_role_and_only_the_post_checks_use_postgres(self):
        _, _, _, sent, users = self.run_migration()
        self.assertEqual(users[0], "personal_backup")
        self.assertEqual(self.admin_sessions, ["postgres"] * 5)  # before the chain, before each file, after the chain

    def test_migration_plan_is_read_with_its_own_scope_and_fields(self):
        fields, scope = RUNNER["MIGRATE_FIELDS"], RUNNER["MIGRATE_SCOPE"]
        values = {k: "x" for k in fields} | {"scope": scope, "revision": "1" * 40, "opens": 1, "expires": 7201}
        plan = canonical(values)
        command = Mock(side_effect=[b"1" * 40, b"", b"x"])
        with patch.dict(RUNNER["read_plan"].__globals__, {"protected": Mock(return_value=plan),
                                                          "remaining": Mock(return_value=100), "command": command}):
            read = RUNNER["read_plan"](Path("/p"), sha256(plan).hexdigest(), ROOT, scope, fields, "migration", tmpfs=False)
            self.assertEqual(read["container"], "x")
            self.assertEqual(command.call_count, 3)  # no tmpfs probe for the production apply
            with self.assertRaisesRegex(ValueError, "owner-approved rehearsal plan"):
                RUNNER["read_plan"](Path("/p"), sha256(plan).hexdigest(), ROOT)  # the rehearsal scope refuses it


class CustodyTests(unittest.TestCase):
    def run_custody(self, tip=None, scrubbed_ns=None, mode=0o600, epoch=EPOCH, stop=True, links=False,
                    names=RUNNER["PASSFILES"]):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            passfiles = []
            for name in names:
                passfile = root / name
                passfile.write_text("do-not-read")
                passfile.chmod(mode)
                passfiles.append(passfile)
            if links and passfiles:
                os.link(passfiles[0], root / "second")

            def command(*args, **kwargs):
                if args[1] == "inspect":
                    image, project, service = RUNNER["PERSONAL_DB"]
                    return f"{image} {project} {service}".encode()
                if args[1] == "ps":
                    return b"db"
                return json.dumps({"epoch": epoch, "enabled": False}).encode()

            head = tip or dict(HEAD)
            manifest = {"head": dict(HEAD), "scrubbed_ns": scrubbed_ns or time.time_ns()}
            replacements = {"command": command, "private_root": lambda path: path, "_stopped": Mock(
                side_effect=None if stop else PermissionError), "private_bytes": lambda r, n, m: b"k" * 32,
                "_read_manifest": lambda r, k: (manifest, None), "_read_json": lambda r, n: head,
                "open": Mock(side_effect=AssertionError("passfile read"))}
            with patch.dict(RUNNER["custody"].__globals__, replacements):
                return RUNNER["custody"](CONTAINER, root, root / "j", root / "t", root / "c", passfiles)

    def test_a_current_epoch_summary_has_no_secret_material(self):
        summary = self.run_custody()
        self.assertTrue(summary["ok"])
        self.assertEqual((summary["epoch"], summary["enabled"], summary["scrub_required"]), (EPOCH, False, False))
        self.assertTrue(summary["checks"]["scrub_current"])
        self.assertNotIn("do-not-read", json.dumps(summary))
        self.assertNotIn("kkkk", json.dumps(summary))
        self.assertEqual(list(summary["passfiles"].values()), [True] * 3)

    def test_a_stale_scrub_is_reported_and_fails_the_summary(self):
        summary = self.run_custody(scrubbed_ns=time.time_ns() - RUNNER["SCRUB_MAX_AGE_NS"] - 10**9)
        self.assertTrue(summary["scrub_required"])
        self.assertFalse(summary["checks"]["scrub_current"])
        self.assertFalse(summary["ok"])

    def test_missing_or_incomplete_passfiles_fail(self):
        self.assertFalse(self.run_custody(names=())["ok"])
        self.assertFalse(self.run_custody(names=RUNNER["PASSFILES"][:2])["ok"])
        self.assertFalse(self.run_custody(names=("x.pgpass", *RUNNER["PASSFILES"][:2]))["ok"])

    def test_hard_checks_fail_closed(self):
        self.assertFalse(self.run_custody(epoch="00000000-0000-0000-0000-0000000000aa")["ok"])
        self.assertFalse(self.run_custody(mode=0o640)["ok"])
        self.assertFalse(self.run_custody(links=True)["ok"])
        with self.assertRaises(ValueError):
            self.run_custody(tip={**HEAD, "sequence": 1})
        with self.assertRaises(PermissionError):
            self.run_custody(stop=False)


class ScrubTests(unittest.TestCase):
    def setUp(self):
        self.calls = Mock()

    def run_scrub(self, stop=True, sessions="0", locks="0", epoch=EPOCH, tip_after=None, sessions_after=None):
        calls, reads, seen = self.calls, [], []

        def command(*args, **kwargs):
            if args[1] == "inspect":
                image, project, service = RUNNER["PERSONAL_DB"]
                return f"{image} {project} {service}".encode()
            if args[1] == "ps":
                return b"db"
            statement = kwargs["data"].decode()
            if RUNNER["SCRUB_SESSIONS"].rstrip(";") in statement:
                seen.append("s")
                return (sessions if len(seen) == 1 or sessions_after is None else sessions_after).encode()
            if RUNNER["LOCKS"].rstrip(";") in statement:
                return locks.encode()
            return json.dumps({"epoch": epoch, "enabled": False}).encode()

        class Tip:
            def read(self):
                reads.append(1)
                return dict(HEAD) if len(reads) == 1 or tip_after is None else tip_after

        manifest = {"head": dict(HEAD), "scrubbed_ns": 123}
        scrubber = Mock(scrub=calls)
        replacements = {"command": command, "private_root": lambda path: path, "_stopped": Mock(
            side_effect=None if stop else PermissionError), "private_bytes": lambda r, n, m: b"k" * 32,
            "FileHeadCustody": lambda root: Tip(), "SegmentedJournal": scrubber,
            "_read_manifest": lambda r, k: (manifest, None), "_read_json": lambda r, n: dict(HEAD)}
        with patch.dict(RUNNER["scrub"].__globals__, replacements):
            result = RUNNER["scrub"](CONTAINER, Path("/o"), Path("/j"), Path("/t"), Path("/c"))
        return result, calls

    def test_success_scrubs_once_with_the_tip_and_never_rebuilds(self):
        result, calls = self.run_scrub()
        calls.assert_called_once_with(Path("/j"), b"k" * 32, trusted_head=HEAD, rebuild=False)
        self.assertEqual(result, dict(epoch=EPOCH, scrubbed_ns=123,
                                      head_sha256=sha256(canonical(HEAD)).hexdigest()))

    def test_every_refusal_before_the_scrub_never_calls_it(self):
        for label, kwargs, exception in (("stop", dict(stop=False), PermissionError),
                                         ("session", dict(sessions="1"), ValueError),
                                         ("lock", dict(locks="1"), ValueError),
                                         ("epoch", dict(epoch="00000000-0000-0000-0000-0000000000aa"), ValueError)):
            with self.subTest(label), self.assertRaises(exception):
                self.run_scrub(**kwargs)
            self.calls.assert_not_called()

    def test_tip_changed_or_session_appearing_during_the_scrub_refuses(self):
        with self.assertRaisesRegex(ValueError, "Independent tip changed"):
            self.run_scrub(tip_after={**HEAD, "sequence": 8})
        with self.assertRaisesRegex(ValueError, "no other client session"):
            self.run_scrub(sessions="0", sessions_after="1")


class VerifyRestoreTests(unittest.TestCase):
    def run_verify(self, **kwargs):
        outcome, evidence, docker, decrypt = RehearsalTests().run_rehearsal(verify=True, **kwargs)
        return outcome, docker

    def test_success_writes_exactly_the_review_the_planned_cutover_requires(self):
        written = {}
        real = RUNNER["exclusive"]

        def spy(path, data):
            written[Path(path).name] = data
            return real(path, data)

        with patch.dict(RUNNER["verify_restore"].__globals__, {"exclusive": spy}):
            outcome, docker = self.run_verify()
        self.assertIsInstance(outcome, dict)
        review = {"archive_sha256": DIGEST, "history_sha256": HISTORY, "restored": True}
        self.assertEqual(written["restore-review.json"], canonical(review))
        # planned_cutover.plan_bytes: proof == {archive_sha256, history_sha256: baseline["history_sha256"], restored}
        self.assertEqual(json.loads(written["restore-review.json"]),
                         {"archive_sha256": DIGEST, "history_sha256": HISTORY, "restored": True})
        verification = json.loads(written["restore-verification.json"])
        self.assertTrue(verification["inventory_equal"] and verification["history_equal"])
        self.assertEqual(verification["scope"], "release restore verification")
        self.assertFalse(any(m.startswith("-- migration") for m in docker.sent))
        self.assertTrue(any("SET SESSION AUTHORIZATION personal_backup" in m for m in docker.sent))
        self.assertEqual(docker.live, set())

    def test_inventory_or_history_mismatch_refuses_without_a_review(self):
        for kwargs, reason in (({"captured": {**PRINTS, "occurrence": [2, "e" * 64]}}, "equals the captured parked database"),
                               ({"fail": "history"}, "baseline history")):
            written = {}
            real = RUNNER["exclusive"]
            with self.subTest(reason=reason), patch.dict(
                    RUNNER["verify_restore"].__globals__,
                    {"exclusive": lambda path, data, w=written, r=real: (w.update({Path(path).name: data}), r(path, data))}):
                outcome, docker = self.run_verify(**kwargs)
            self.assertRegex(str(outcome), reason)
            self.assertNotIn("restore-review.json", written)
            self.assertFalse(any(m.startswith("-- migration") for m in docker.sent))
            self.assertEqual(docker.live, set())

    def test_the_release_schema_probe_requires_every_router_function_and_override_offer(self):
        probe = RUNNER["SCHEMA_RELEASE"]
        self.assertIn("beta.override_offer", probe)
        for function in RUNNER["ROUTER_FUNCTIONS"]:
            self.assertIn(f"to_regprocedure('{function}') IS NOT NULL", probe)


class UtcReaderTests(unittest.TestCase):
    def test_every_live_statement_is_read_only_repeatable_read_under_utc(self):
        seen = []

        def command(*args, **kwargs):
            seen.append((kwargs.get("data") or b"").decode())
            return b""

        with patch.dict(RUNNER["reader"].__globals__, {"command": command}):
            RUNNER["reader"](CONTAINER)("SELECT 1")
        data, = seen
        head = "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL TIME ZONE 'UTC';"
        self.assertTrue(data.startswith(head))
        self.assertLess(data.index("SET LOCAL TIME ZONE 'UTC'"), data.index("SELECT 1"))
        self.assertTrue(data.rstrip().endswith("ROLLBACK;"))

    def test_legacy_state_reads_only_through_that_wrapper(self):
        seen = []

        def command(*args, **kwargs):
            data = (kwargs.get("data") or b"").decode()
            seen.append(data)
            if "cutover_baseline" in data:
                return json.dumps({"epoch": EPOCH}).encode()
            if "pg_tables" in data:
                return "\n".join(TABLES).encode()
            if "jsonb_object_agg" in data:
                return json.dumps({t: PRINTS[t] for t in TABLES}).encode()
            if "journal_intent" in data:
                return f"{EPOCH}|{RAW_HEAD}".encode()
            return b"f"

        replacements = {"command": command, "private_root": lambda path: path,
                        "private_bytes": lambda r, n, m: b"k" * 32,
                        "_read_manifest": lambda r, k: ({"head": HEAD}, None), "_read_json": lambda r, n: HEAD}
        with patch.dict(RUNNER["legacy_state"].__globals__, replacements):
            RUNNER["legacy_state"](RUNNER["reader"](CONTAINER), "/j", "/t", "/c")
        self.assertGreaterEqual(len(seen), 5)
        for data in seen:
            self.assertTrue(data.startswith("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL TIME ZONE 'UTC';"))
            self.assertTrue(data.rstrip().endswith("ROLLBACK;"))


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
