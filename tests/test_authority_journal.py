import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

from dincharya.authority_journal import (
    AuthenticationError, AuthorityJournal, DuplicateOperation, EncodingError,
    HeadMismatchError, InvalidTransition, TrustedHeadError, TruncatedRecordError,
    WriterLocked, canonical, record_bytes,
)

KEY = bytes(range(32))
STREAM = "11111111-1111-4111-8111-111111111111"
EPOCH = "22222222-2222-4222-8222-222222222222"
D = [f"{value}" * 64 for value in "123456789abcdef"]
OP = "33333333-3333-4333-8333-333333333333"
RULE = "44444444-4444-4444-8444-444444444444"
PROPOSAL = "55555555-5555-4555-8555-555555555555"
CHECKPOINT = "66666666-6666-4666-8666-666666666666"
REPO = Path(__file__).resolve().parents[1]


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "journal"

    def create(self):
        return AuthorityJournal.create(self.root, KEY, stream_id=STREAM, authority_epoch=EPOCH)

    def grant(self, journal, operation=OP, version=1):
        return journal.begin("grant_authorization", {
            "profile_sha256": D[0], "qualification_sha256": D[1], "authorization_version": version,
        }, {"candidate_sha256": D[2], "expires_at": "2027-01-02T03:04:05Z"}, operation_id=operation)

    def publication(self, journal, operation=None):
        return journal.begin("profile_publication", {
            "profile_sha256": D[0], "qualification_sha256": D[1], "authorization_version": 1,
        }, {}, operation_id=operation)

    def withdrawal(self, journal, operation=None):
        return journal.begin("profile_withdrawal", {"profile_sha256": D[0]},
                             {"reason_sha256": D[3]}, operation_id=operation)

    def approval(self, journal, operation=None):
        return journal.begin("approval_consumption", {
            "proposal_id": PROPOSAL, "revision": 1, "decision": "accept",
        }, {"request_id": 101, "receipt_sha256": D[4]}, operation_id=operation)

    def reminder(self, journal, operation=None):
        return journal.begin("reminder", {
            "rule_id": RULE, "occurrence_start": "2027-01-02T03:04:05Z", "offset_minutes": 0,
            "attempt_lease": "77777777-7777-4777-8777-777777777777", "attempt_number": 1,
        }, {}, operation_id=operation)

    def checkpoint(self, journal, operation=None, checkpoint_id=CHECKPOINT):
        return journal.checkpoint(checkpoint_id, D[5], D[6], operation_id=operation)

    def run_child(self, body):
        environment = dict(os.environ, PYTHONPATH=str(REPO), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-B", "-c", body], env=environment,
                              capture_output=True, text=True, timeout=15)

    def test_append_reopen_determinism_permissions_and_checkpoint(self):
        with self.create() as journal:
            intent = self.grant(journal)
            raw = (self.root / "journal.log").read_bytes()
            self.assertEqual(raw, record_bytes(intent))
            self.assertEqual(canonical(json.loads(raw)), raw[:-1])
            journal.finish(OP, "commit")
            self.checkpoint(journal)
            trusted = journal.head
            self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)
            for name in ("journal.log", "head.json", "checkpoint.json", "writer.lock"):
                self.assertEqual(stat.S_IMODE((self.root / name).stat().st_mode), 0o600)
        verified = AuthorityJournal.read(self.root, KEY, trusted_head=trusted)
        self.assertEqual(len(verified.records), 3)
        self.assertEqual(verified.head, trusted)
        self.assertEqual(AuthorityJournal.checkpoint_head(self.root, KEY), trusted)
        inspection = AuthorityJournal.inspect(self.root, KEY, trusted_head=trusted)
        self.assertTrue(inspection.valid)
        self.assertEqual(len(inspection.completed_operations), 2)
        self.assertEqual(inspection.unresolved_intents, ())
        self.assertEqual(inspection.blockers, ())

    def test_concurrent_writer_is_rejected_without_corrupting_history(self):
        with self.create() as journal:
            code = f"""
from dincharya.authority_journal import AuthorityJournal, WriterLocked
import sys
try:
    AuthorityJournal.open({str(self.root)!r}, bytes.fromhex({KEY.hex()!r}))
except WriterLocked:
    sys.exit(17)
sys.exit(0)
"""
            result = self.run_child(code)
            self.assertEqual(result.returncode, 17, result.stderr)
            self.grant(journal)
            journal.finish(OP, "commit")
        self.assertEqual(len(AuthorityJournal.read(self.root, KEY).records), 2)

    def test_wrong_key_tampering_truncation_and_reordering_fail(self):
        with self.create() as journal:
            self.grant(journal)
            journal.finish(OP, "commit")
        with self.assertRaises(AuthenticationError):
            AuthorityJournal.read(self.root, bytes(32))

        original = (self.root / "journal.log").read_bytes()
        changed = original.replace(b'"authorization_version":1', b'"authorization_version":2', 1)
        (self.root / "journal.log").write_bytes(changed)
        with self.assertRaises(AuthenticationError):
            AuthorityJournal.read(self.root, KEY)
        (self.root / "journal.log").write_bytes(original)
        head_path = self.root / "head.json"
        authenticated_head = head_path.read_bytes()
        malformed_head = json.loads(authenticated_head)
        malformed_head["auth_tag"] = "é" * 64
        head_path.write_bytes(canonical(malformed_head))
        with self.assertRaises(AuthenticationError):
            AuthorityJournal.read(self.root, KEY)
        head_path.write_bytes(authenticated_head)
        with self.assertRaises(HeadMismatchError):
            lines = original.splitlines(keepends=True)
            (self.root / "journal.log").write_bytes(lines[1] + lines[0])
            AuthorityJournal.read(self.root, KEY)
        (self.root / "journal.log").write_bytes(original)
        with self.assertRaises(TruncatedRecordError):
            (self.root / "journal.log").write_bytes(original[:-17])
            AuthorityJournal.read(self.root, KEY)

    def test_valid_prefix_rollback_and_fork_require_independent_head(self):
        with self.create() as journal:
            self.grant(journal)
            old_log = (self.root / "journal.log").read_bytes()
            old_head = (self.root / "head.json").read_bytes()
            journal.finish(OP, "commit")
            trusted = journal.head
        (self.root / "journal.log").write_bytes(old_log)
        (self.root / "head.json").write_bytes(old_head)
        self.assertEqual(len(AuthorityJournal.read(self.root, KEY).records), 1)
        with self.assertRaises(TrustedHeadError):
            AuthorityJournal.read(self.root, KEY, trusted_head=trusted)

        other = Path(self.temporary.name) / "other"
        with AuthorityJournal.create(other, KEY, stream_id=STREAM, authority_epoch=EPOCH) as journal:
            self.withdrawal(journal)
            fork = journal.head
        with self.assertRaises(TrustedHeadError):
            AuthorityJournal.read(self.root, KEY, trusted_head=fork)

    def test_duplicate_operations_and_invalid_transitions_fail_closed(self):
        with self.create() as journal:
            self.grant(journal)
            with self.assertRaises(DuplicateOperation):
                self.grant(journal)
            with self.assertRaises(DuplicateOperation):
                self.grant(journal, operation=str(uuid4()))
            with self.assertRaises(InvalidTransition):
                journal.finish(OP, "activate")
            journal.finish(OP, "commit")
            with self.assertRaises(InvalidTransition):
                journal.finish(OP, "commit")
            self.publication(journal)
            with self.assertRaises(DuplicateOperation):
                self.publication(journal)
            self.approval(journal)
            with self.assertRaises(DuplicateOperation):
                self.approval(journal)
            self.withdrawal(journal)
            with self.assertRaises(InvalidTransition):
                self.grant(journal, operation=str(uuid4()), version=2)
            with self.assertRaises(InvalidTransition):
                journal.finish(str(uuid4()), "commit")

    def test_uncertain_and_final_reminders_cannot_be_resent(self):
        with self.create() as journal:
            intent = self.reminder(journal)
            journal.reminder_outcome(intent["operation_id"], "uncertain", D[7])
            with self.assertRaises(InvalidTransition):
                self.reminder(journal)
            self.checkpoint(journal)
            trusted = journal.head
        inspection = AuthorityJournal.inspect(self.root, KEY, trusted_head=trusted)
        self.assertTrue(inspection.valid)
        self.assertEqual(len(inspection.unresolved_intents), 1)
        self.assertEqual(inspection.final_deliveries, ())
        self.assertTrue(any(item.startswith("unresolved_intent:") for item in inspection.blockers))

        other = Path(self.temporary.name) / "sent"
        with AuthorityJournal.create(other, KEY, stream_id=STREAM, authority_epoch=EPOCH) as journal:
            intent = self.reminder(journal)
            journal.reminder_outcome(intent["operation_id"], "sent", D[8])
            with self.assertRaises(InvalidTransition):
                self.reminder(journal)
            self.checkpoint(journal)
            trusted = journal.head
        inspection = AuthorityJournal.inspect(other, KEY, trusted_head=trusted)
        self.assertEqual(len(inspection.final_deliveries), 1)
        self.assertEqual(inspection.final_deliveries[0]["receipt_sha256"], D[8])

    def test_missing_head_unresolved_negative_and_invalid_inspection_fail_closed(self):
        with self.create() as journal:
            intent = self.withdrawal(journal)
            self.checkpoint(journal)
            trusted = journal.head
        missing = AuthorityJournal.inspect(self.root, KEY)
        self.assertFalse(missing.valid)
        self.assertEqual(missing.blockers, ("trusted_head_required",))
        inspection = AuthorityJournal.inspect(self.root, KEY, trusted_head=trusted)
        self.assertTrue(inspection.valid)
        self.assertEqual([record["operation_id"] for record in inspection.unresolved_intents],
                         [intent["operation_id"]])
        self.assertEqual(len(inspection.negative_authority), 1)
        self.assertTrue(any(item.startswith("negative_authority:") for item in inspection.blockers))
        (self.root / "journal.log").write_bytes(b"{not-json}\n")
        invalid = AuthorityJournal.inspect(self.root, KEY, trusted_head=trusted)
        self.assertFalse(invalid.valid)
        self.assertEqual(invalid.final_deliveries, ())

    def test_epoch_renewal_and_explicit_recovery_activation_contract(self):
        renewed = "88888888-8888-4888-8888-888888888888"
        with self.create() as journal:
            self.checkpoint(journal)
            checkpoint = journal.head["record_digest"]
            journal.renew_epoch(renewed, D[6], checkpoint)
            operation = journal.begin("recovery_activation", {"recovery_epoch": renewed}, {
                "reconciliation_sha256": D[11], "owner_authorization_sha256": D[12],
                "checkpoint_sha256": checkpoint,
            })["operation_id"]
            journal.finish(operation, "activate")
            self.checkpoint(journal, operation=str(uuid4()), checkpoint_id=str(uuid4()))
            trusted = journal.head
            self.assertEqual(journal.head["authority_epoch"], renewed)
            self.assertEqual(journal.head["recovery_generation"], 2)
        inspection = AuthorityJournal.inspect(self.root, KEY, trusted_head=trusted)
        self.assertTrue(inspection.valid)
        self.assertEqual(len(inspection.completed_operations), 4)

    def test_payload_bounds_and_schema_exclude_untyped_text(self):
        with self.create() as journal:
            with self.assertRaises(EncodingError):
                journal.begin("profile_withdrawal", {"profile_sha256": D[0], "title": "private schedule"},
                              {"reason_sha256": D[3]})
            with self.assertRaises(EncodingError):
                journal.begin("reminder", {"rule_id": RULE}, {})
            with self.assertRaises(ValueError):
                AuthorityJournal.create(Path(self.temporary.name) / "weak", b"short")

    def test_aborted_negative_is_cleared_and_epoch_activation_cannot_be_reused(self):
        renewed = "88888888-8888-4888-8888-888888888888"
        with self.create() as journal:
            operation = self.withdrawal(journal)["operation_id"]
            journal.finish(operation, "abort")
            self.grant(journal)
            journal.finish(OP, "commit")
            self.checkpoint(journal)
            checkpoint = journal.head["record_digest"]
            journal.renew_epoch(renewed, D[6], checkpoint)
            with self.assertRaises(InvalidTransition):
                journal.renew_epoch(EPOCH, D[6], checkpoint)
            with self.assertRaises(InvalidTransition):
                journal.begin("recovery_activation", {"recovery_epoch": EPOCH}, {
                    "reconciliation_sha256": D[11], "owner_authorization_sha256": D[12],
                    "checkpoint_sha256": checkpoint,
                })
            trusted = journal.head
        inspection = AuthorityJournal.inspect(self.root, KEY, trusted_head=trusted)
        self.assertTrue(inspection.valid)
        self.assertEqual(inspection.negative_authority, ())
        self.assertEqual(inspection.unresolved_intents, ())

    def test_stable_delivery_unresolved_and_bounded_retries(self):
        with self.create() as journal:
            original = self.reminder(journal)
            def retry(number, *, lease=None, offset=0):
                return journal.begin("reminder", dict(original["object"], attempt_number=number,
                                                      attempt_lease=lease or str(uuid4()),
                                                      offset_minutes=offset), {})
            with self.assertRaises(InvalidTransition):
                retry(2)
            with self.assertRaises(InvalidTransition):
                retry(1, lease=original["object"]["attempt_lease"], offset=15)
            journal.reminder_outcome(original["operation_id"], "rejected", D[0])
            for n in (1, 3):
                with self.assertRaises(InvalidTransition):
                    retry(n)
            for n in range(2, 6):
                record = retry(n)
                journal.reminder_outcome(record["operation_id"], "rejected", D[0])
            with self.assertRaises(EncodingError):
                retry(6)

    def test_old_epoch_intent_quarantine_does_not_release_delivery_or_approval(self):
        with self.create() as journal:
            self.checkpoint(journal)
            checkpoint = journal.head["record_digest"]
            send = self.reminder(journal)
            withdrawal = self.withdrawal(journal)
            approval = self.approval(journal)
            epoch = str(uuid4())
            journal.renew_epoch(epoch, D[6], checkpoint)
            with self.assertRaises(InvalidTransition):
                journal.reminder_outcome(send["operation_id"], "sent", D[1])
            with self.assertRaises(InvalidTransition):
                journal.finish(withdrawal["operation_id"], "abort")
            activation = journal.begin("recovery_activation", {"recovery_epoch":epoch}, {
                "reconciliation_sha256":D[2], "owner_authorization_sha256":D[3],
                "checkpoint_sha256":checkpoint})["operation_id"]
            with self.assertRaises(InvalidTransition):
                journal.finish(activation, "activate")
            with self.assertRaises(InvalidTransition):
                journal.reconcile_earlier(send["operation_id"], D[0], D[1])
            for intent in (send, withdrawal, approval):
                sha = __import__("hashlib").sha256(record_bytes(intent)).hexdigest()
                journal.reconcile_earlier(intent["operation_id"], sha, D[1])
                with self.assertRaises(InvalidTransition):
                    journal.reconcile_earlier(intent["operation_id"], sha, D[1])
            journal.finish(activation, "activate")
            with self.assertRaises(InvalidTransition):
                self.reminder(journal)
            with self.assertRaises(DuplicateOperation):
                self.approval(journal)
            trusted = journal.head
        report = AuthorityJournal.inspect(self.root, KEY, trusted_head=trusted)
        self.assertEqual(len(report.reconciled_intents), 3)
        self.assertEqual(len(report.negative_authority), 1)
        self.assertEqual(report.final_deliveries, ())

    def test_activation_abort_and_duplicate_activation(self):
        with self.create() as journal:
            epoch = str(uuid4())
            self.checkpoint(journal)
            checkpoint = journal.head["record_digest"]
            with self.assertRaises(InvalidTransition):
                journal.renew_epoch(epoch, D[0], checkpoint)
            journal.renew_epoch(epoch, D[6], checkpoint)
            with self.assertRaises(InvalidTransition):
                self.approval(journal)
            def intent():
                return journal.begin("recovery_activation", {"recovery_epoch":epoch}, {
                    "reconciliation_sha256":D[2], "owner_authorization_sha256":D[3],
                    "checkpoint_sha256":checkpoint})["operation_id"]
            op = intent()
            with self.assertRaises(InvalidTransition):
                intent()
            journal.finish(op, "abort")
            journal.finish(intent(), "activate")
            with self.assertRaises(InvalidTransition):
                intent()

    def test_checkpoint_authenticates_suffix_without_proving_current_tip(self):
        with self.create() as journal:
            self.checkpoint(journal)
            checkpoint = journal.head
            self.grant(journal)
            current = journal.head
        report = AuthorityJournal.inspect(self.root, KEY, trusted_checkpoint=checkpoint)
        self.assertEqual(report.history_status, "authenticated_suffix")
        self.assertIn("tip_not_independently_proven", report.blockers)
        with self.assertRaises(TrustedHeadError):
            AuthorityJournal.open(self.root, KEY, trusted_head=checkpoint)
        with self.assertRaises(TrustedHeadError):
            AuthorityJournal.read(self.root, KEY, trusted_checkpoint=current)
        records = AuthorityJournal.read(self.root, KEY).records
        (self.root / "journal.log").write_bytes(record_bytes(records[0]))
        (self.root / "head.json").write_bytes(canonical(checkpoint))
        report = AuthorityJournal.inspect(self.root, KEY, trusted_checkpoint=checkpoint)
        self.assertEqual(report.history_status, "checkpoint_only")
        self.assertIn("tip_not_independently_proven", report.blockers)
        with self.assertRaises(TrustedHeadError):
            AuthorityJournal.read(self.root, KEY, trusted_head=current)

    def test_ambiguous_head_replace_poisons_session(self):
        from unittest.mock import patch
        from dincharya.authority_journal import AppendIndeterminate

        with self.create() as journal:
            with patch("dincharya.authority_journal._atomic_write", side_effect=OSError("injected")):
                with self.assertRaises(AppendIndeterminate):
                    self.grant(journal)
            with self.assertRaises(AppendIndeterminate):
                self.grant(journal)
        with self.assertRaises(HeadMismatchError):
            AuthorityJournal.read(self.root, KEY)

    def test_hardlink_and_fifo_reject_without_waiting(self):
        with self.create():
            pass
        head = self.root / "head.json"
        twin = self.root / "alias"
        os.link(head, twin)
        with self.assertRaises(PermissionError):
            AuthorityJournal.read(self.root, KEY)
        twin.unlink()
        head.unlink()
        os.mkfifo(head, 0o600)
        with self.assertRaises(PermissionError):
            AuthorityJournal.read(self.root, KEY)

    def test_authenticated_unknown_phase_is_rejected(self):
        from dincharya.authority_journal import _digest_record, _head, _tag

        with self.create() as journal:
            intent = self.grant(journal)
        intent.pop("auth_tag")
        intent["phase"] = "invented"
        intent["auth_tag"] = _tag(KEY, b"DINCHARYA-JOURNAL-RECORD-v1\0", intent)
        (self.root / "journal.log").write_bytes(record_bytes(intent))
        (self.root / "head.json").write_bytes(canonical(_head(
            KEY, STREAM, 1, 1, _digest_record(intent), EPOCH)))
        with self.assertRaises(InvalidTransition):
            AuthorityJournal.read(self.root, KEY)

    def test_writer_serializes_shared_instance_and_returns_detached_values(self):
        from concurrent.futures import ThreadPoolExecutor

        with self.create() as journal:
            with ThreadPoolExecutor(max_workers=4) as pool:
                records = list(pool.map(lambda version: self.grant(journal, operation=str(uuid4()),
                                                                    version=version), range(1,17)))
            records[0]["object"]["authorization_version"] = 999
            trusted = journal.head
            self.grant(journal, operation=str(uuid4()), version=17)
        self.assertEqual(AuthorityJournal.read(self.root, KEY).head["sequence"], 17)
        with self.assertRaises(TrustedHeadError):
            AuthorityJournal.read(self.root, KEY, trusted_head=trusted)

    def test_sigkill_during_partial_append_leaves_detectable_truncation(self):
        with self.create() as journal:
            trusted = journal.head
        code = f"""
import os, signal
from dincharya.authority_journal import AuthorityJournal
journal = AuthorityJournal.open({str(self.root)!r}, bytes.fromhex({KEY.hex()!r}))
real_write = os.write
def crash(fd, data):
    real_write(fd, data[:17])
    os.kill(os.getpid(), signal.SIGKILL)
os.write = crash
journal.begin('profile_withdrawal', {{'profile_sha256': '{D[0]}'}}, {{'reason_sha256': '{D[3]}'}})
"""
        result = self.run_child(code)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        with self.assertRaises(TruncatedRecordError):
            AuthorityJournal.read(self.root, KEY)
        self.assertFalse(AuthorityJournal.inspect(self.root, KEY, trusted_head=trusted).valid)

    def test_sigkill_after_record_fsync_before_head_is_not_silent_authority(self):
        with self.create() as journal:
            trusted = journal.head
        code = f"""
import os, signal
from dincharya.authority_journal import AuthorityJournal
journal = AuthorityJournal.open({str(self.root)!r}, bytes.fromhex({KEY.hex()!r}))
real_fsync = os.fsync
def crash(fd):
    real_fsync(fd)
    os.kill(os.getpid(), signal.SIGKILL)
os.fsync = crash
journal.begin('profile_withdrawal', {{'profile_sha256': '{D[0]}'}}, {{'reason_sha256': '{D[3]}'}})
"""
        result = self.run_child(code)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        with self.assertRaises(HeadMismatchError):
            AuthorityJournal.read(self.root, KEY)
        inspection = AuthorityJournal.inspect(self.root, KEY, trusted_head=trusted)
        self.assertFalse(inspection.valid)
        self.assertEqual(inspection.blockers, ("head_history_mismatch",))

    def test_sigkill_after_atomic_head_replace_preserves_verifiable_record(self):
        with self.create():
            pass
        code = f"""
import os, signal
from dincharya.authority_journal import AuthorityJournal
journal = AuthorityJournal.open({str(self.root)!r}, bytes.fromhex({KEY.hex()!r}))
real_replace = os.replace
def crash(source, destination):
    real_replace(source, destination)
    os.kill(os.getpid(), signal.SIGKILL)
os.replace = crash
journal.begin('profile_withdrawal', {{'profile_sha256': '{D[0]}'}}, {{'reason_sha256': '{D[3]}'}})
"""
        result = self.run_child(code)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        verified = AuthorityJournal.read(self.root, KEY)
        self.assertEqual(len(verified.records), 1)
        self.assertEqual(verified.head["sequence"], 1)
        inspection = AuthorityJournal.inspect(self.root, KEY, trusted_head=verified.head)
        self.assertTrue(inspection.valid)
        self.assertIn("checkpoint_required", inspection.blockers)
        self.assertEqual(len(inspection.unresolved_intents), 1)

    def test_sigkill_during_checkpoint_update_preserves_previous_checkpoint(self):
        with self.create() as journal:
            self.checkpoint(journal)
            previous = (self.root / "checkpoint.json").read_bytes()
        code = f"""
import os, signal
from dincharya.authority_journal import AuthorityJournal
journal = AuthorityJournal.open({str(self.root)!r}, bytes.fromhex({KEY.hex()!r}))
real_replace = os.replace
def crash(source, destination):
    if str(destination).endswith('checkpoint.json'):
        os.kill(os.getpid(), signal.SIGKILL)
    real_replace(source, destination)
os.replace = crash
journal.checkpoint('99999999-9999-4999-8999-999999999999', '{D[5]}', '{D[6]}')
"""
        result = self.run_child(code)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        self.assertEqual((self.root / "checkpoint.json").read_bytes(), previous)
        self.assertEqual(len(AuthorityJournal.read(self.root, KEY).records), 2)
        with self.assertRaises(TrustedHeadError):
            AuthorityJournal.checkpoint_head(self.root, KEY)


if __name__ == "__main__":
    unittest.main()
