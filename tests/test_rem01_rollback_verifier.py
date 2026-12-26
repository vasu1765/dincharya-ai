"""Exercise the unsigned pre-0033 recovery evidence contract with invented data."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import runpy
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from dincharya.authority_journal import canonical

ROOT = Path(__file__).resolve().parents[1]
VERIFY = runpy.run_path(str(ROOT / "scripts/rem01_rollback_verify.py"))
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    RUNNER = runpy.run_path(str(ROOT / "scripts/restore-rem01-rollback.py"))
OLD_EPOCH = "00000000-0000-0000-0000-000000000001"
FENCED_EPOCH = "00000000-0000-0000-0000-000000000002"


class RollbackVerifierTests(unittest.TestCase):
    def setUp(self):
        self.cap = {
            "schema": 32, "artifact": "a" * 64 + ".cms", "epoch": OLD_EPOCH, "database_head": "d" * 64,
            "baseline": {"database": VERIFY["DB"], "system": "100", "database_oid": 1,
                         "epoch": OLD_EPOCH, "history_sha256": "e" * 64, "cursor": 17},
            "journal_head": {"authority_epoch": OLD_EPOCH},
            "tables": {f"history_{chr(97 + i // 26)}{chr(97 + i % 26)}": [1, "f" * 64] for i in range(52)},
        }
        self.cap["tables"]["authority"] = [1, "1" * 64]
        bind = {"archive_sha256": "a" * 64, "capture_sha256": sha256(canonical(self.cap)).hexdigest(),
                "container": "b" * 64, "nonce": "c" * 24}
        self.before = {"binding": bind, "phase": "before", "observation": {"cluster": "200", "tables_verified": 53}}
        self.after = {"binding": bind.copy(), "phase": "after",
                      "observation": {"cluster": "200", "fenced_epoch": FENCED_EPOCH, "unchanged_tables": 52}}

    def test_unsigned_payload_uses_exact_legacy_fields(self):
        payload, receipt = VERIFY["unsigned_handoff"](self.cap, self.before, self.after, "1" * 40)
        self.assertEqual(payload, canonical({
            "version": 1, "scope": "pre-0033 rollback", "ciphertext_sha256": "a" * 64,
            "trusted_tip_sha256": sha256(canonical(self.cap["journal_head"])).hexdigest(),
            "database_head_sha256": "d" * 64, "history_sha256": "e" * 64,
            "epoch": OLD_EPOCH, "restore_fenced": True, "origin_cluster": "100",
            "restore_cluster": "200", "tables_verified": 53,
        }))
        details = json.loads(receipt)
        self.assertEqual(details["revision"], "1" * 40)
        self.assertEqual(details["payload_sha256"], sha256(payload).hexdigest())

    def test_handoff_rejects_a_different_container_or_capture(self):
        self.after["binding"]["container"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            VERIFY["unsigned_handoff"](self.cap, self.before, self.after, "1" * 40)
        self.after["binding"] = self.before["binding"]
        self.cap["baseline"]["cursor"] = 18
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            VERIFY["unsigned_handoff"](self.cap, self.before, self.after, "1" * 40)

    def test_before_requires_all_table_fingerprints(self):
        scratch = Mock()
        scratch.query.side_effect = ["200", "t", "\n".join(self.cap["tables"]), "{}"]
        with self.assertRaisesRegex(ValueError, "table fingerprints"):
            VERIFY["observe"](scratch, self.cap, "before")

    def test_before_accepts_an_empty_grant_abort_ledger(self):
        previous = "d" * 64
        self.cap["database_head"] = sha256(canonical({
            "prior_database_head": previous, "grant_aborts": None,
        })).hexdigest()
        scratch_type = VERIFY["Scratch"]
        scratch = object.__new__(scratch_type)
        restored = {**self.cap["baseline"], "system": "200", "database_oid": 2}
        with patch.object(scratch, "query", side_effect=[
            "200", "t", "\n".join(self.cap["tables"]), json.dumps(self.cap["tables"]),
            "t", f"{OLD_EPOCH}|{previous}", json.dumps(restored), "f", "t", "",
        ]):
            result = VERIFY["observe"](scratch, self.cap, "before")
        self.assertEqual(result, self.before["observation"])

    def test_before_rejects_a_sending_slot(self):
        scratch = Mock()
        scratch.query.side_effect = ["200", "t", "\n".join(self.cap["tables"]),
                                     json.dumps(self.cap["tables"]), "f"]
        with self.assertRaisesRegex(ValueError, "in-flight delivery"):
            VERIFY["observe"](scratch, self.cap, "before")

    def test_after_requires_disabled_renewed_authority_and_no_live_work(self):
        for enabled, unexpected_work in ((False, False), (True, False), (False, True)):
            with self.subTest(enabled=enabled, unexpected_work=unexpected_work):
                scratch = Mock()
                scratch.query.side_effect = [
                    "200", "t", "\n".join(self.cap["tables"]),
                    json.dumps({k: v for k, v in self.cap["tables"].items() if k != "authority"}),
                    json.dumps({"authority": [[FENCED_EPOCH, enabled]], "fences": [[FENCED_EPOCH, OLD_EPOCH]],
                                "unfenced": unexpected_work}),
                ]
                if enabled or unexpected_work:
                    with self.assertRaisesRegex(ValueError, "must be fenced"):
                        VERIFY["observe"](scratch, self.cap, "after", self.before["observation"])
                else:
                    self.assertEqual(VERIFY["observe"](scratch, self.cap, "after", self.before["observation"]),
                                     self.after["observation"])

    def test_container_requires_network_none_and_verifier_queries_read_only(self):
        container = "b" * 64
        nonce = "c" * 24
        config = {"Id": container, "Image": VERIFY["PG"], "Config": {"Labels": {VERIFY["LABEL"]: nonce}},
                  "HostConfig": {"NetworkMode": "none", "PortBindings": {}, "Privileged": False,
                                 "Tmpfs": {"/var/lib/postgresql/data": ""}}, "Mounts": []}
        scratch_type = VERIFY["Scratch"]
        with patch.dict(scratch_type.__init__.__globals__, {"docker": Mock(side_effect=[json.dumps([config]), "1"])}):
            scratch = scratch_type(container, nonce)
            self.assertEqual(scratch.query("SELECT 1"), "1")
            query = scratch_type.query.__globals__["docker"].call_args.kwargs["sql"]
            self.assertIn("REPEATABLE READ READ ONLY", query)
            self.assertTrue(query.endswith("ROLLBACK;"))
        config["HostConfig"]["NetworkMode"] = "bridge"
        with patch.dict(scratch_type.__init__.__globals__, {"docker": Mock(return_value=json.dumps([config]))}):
            with self.assertRaisesRegex(ValueError, "scratch isolation"):
                scratch_type(container, nonce)


    def test_restore_releases_scratch_and_only_emits_payload_on_success(self):
        container = "b" * 64
        nonce = "c" * 24
        digest = "a" * 64
        real_tmp = TemporaryDirectory
        for fail in (None, "before", "after", "cleanup"):
            with self.subTest(fail=fail), real_tmp() as temp:
                root = Path(temp)
                archive = root / (digest + ".cms")
                archive.write_bytes(b"fake sealed bytes")
                archive.chmod(0o600)
                output = root / "output"
                output.mkdir()
                plan = {
                    "archive_root": root, "archive_sha256": digest, "recipient_pem": root / "cert",
                    "recipient_sha256": sha256(b"certificate").hexdigest(), "recovery_key": root / "cms-key",
                    "operator_root": str(root), "capture": str(root / "capture"),
                    "capture_sha256": self.before["binding"]["capture_sha256"], "revision": "1" * 40,
                }
                calls = []
                def command(*args, **kwargs):
                    calls.append(args)
                    if args[0] == sys.executable:
                        phase = args[3]
                        if phase == fail:
                            raise subprocess.CalledProcessError(1, args)
                        return canonical(self.before if phase == "before" else self.after)
                    if args[1] == "run":
                        return container.encode()
                    if args[1] == "ps":
                        return container.encode() if not any(c[1] == "rm" for c in calls) else b""
                    if args[1] == "inspect":
                        return nonce.encode()
                    if args[1] == "rm" and fail == "cleanup":
                        raise subprocess.CalledProcessError(1, args)
                    if args[1] == "exec":
                        if args[3] == "cat":
                            return b"postgres"
                        if kwargs.get("data") == b"SELECT 1;":
                            return b"1"
                    return b""
                restore = RUNNER["isolated_restore"]
                replacements = {
                    "command": command, "remaining": Mock(return_value=180), "Scratch": Mock(),
                    "_ciphertext": Mock(return_value=archive.name), "protected": Mock(return_value=b"certificate"),
                    "decrypt": Mock(), "TemporaryDirectory": lambda **kwargs: real_tmp(dir=temp),
                }
                with patch.dict(restore.__globals__, replacements), patch("secrets.token_hex", return_value=nonce):
                    if fail:
                        with self.assertRaises(subprocess.CalledProcessError):
                            restore(plan, self.cap, output, ROOT, b"invented")
                    else:
                        restore(plan, self.cap, output, ROOT, b"invented")
                self.assertTrue(any(args[1] == "rm" and args[-1] == container for args in calls))
                self.assertEqual((output / archive.with_suffix(".json").name).exists(), fail is None)
                self.assertEqual(list(output.glob("*.sig")), [])
