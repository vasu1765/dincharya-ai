import os
from pathlib import Path
import shutil
import signal
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dincharya.authority_journal import (
    AppendIndeterminate, AuthenticationError, AuthorityJournal, InvalidTransition, JournalError,
    TrustedHeadError, TrustedHeadRequired, _atomic_write, _digest_record, _read_json, canonical,
)
from dincharya.journal_replay_index import EMPTY_ROOT, ReplayIndex
from dincharya import segmented_journal
from dincharya.segmented_journal import INDEX, SCRUB_MAX_AGE_NS, SegmentedJournal, migrate_offline


KEY = b"j"*32


class FileTip:
    """Synthetic durable custody fixture in a separate test directory."""

    def __init__(self, directory):
        self.directory = directory

    def setup(self, head):
        self.directory.mkdir(mode=0o700)
        _atomic_write(self.directory,"pin.json",canonical(head))

    def read(self):
        return _read_json(self.directory,"pin.json")

    def advance(self, expected, updated):
        if self.read() != expected:
            return False
        _atomic_write(self.directory,"pin.json",canonical(updated))
        return True


def checkpoint(journal):
    return journal.checkpoint(str(uuid4()),"1"*64,"2"*64)


def reminder(journal, rule, number=1):
    return journal.begin("reminder",dict(rule_id=rule,occurrence_start="2026-12-03T10:00:00Z",
                                          offset_minutes=0,attempt_lease=str(uuid4()),attempt_number=number),{})


class SegmentedTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.path = self.root/"stream"
        self.pin = FileTip(self.root/"custody")

    def create(self):
        writer = SegmentedJournal.create(self.path,KEY)
        self.pin.setup(writer.head)
        writer.bind_tip_custodian(self.pin)
        return writer

    def test_requires_independent_custody_for_append(self):
        with SegmentedJournal.create(self.path,KEY) as writer:
            with self.assertRaises(TrustedHeadRequired):
                checkpoint(writer)
            self.pin.setup(writer.head)
        with SegmentedJournal.open(self.path,KEY) as writer:
            with self.assertRaises(TrustedHeadRequired):
                writer.bind_tip_custodian(self.pin)

    def test_legacy_migration_retains_exact_records_pins_and_delivery_fencing(self):
        old_path = self.root/"original"
        rule = str(uuid4())
        profile = dict(profile_sha256="3"*64)
        with AuthorityJournal.create(old_path,KEY) as old:
            checkpoint(old)
            first = reminder(old,rule)
            old.reminder_outcome(first["operation_id"],"sent","4"*64)
            withdrawal = old.begin("profile_withdrawal",profile,dict(reason_sha256="5"*64))
            old.finish(withdrawal["operation_id"],"commit")
            prior = old.begin("approval_consumption",dict(proposal_id=str(uuid4()),revision=1,decision="accept"),
                              dict(request_id=123,receipt_sha256="6"*64))
            old.finish(prior["operation_id"],"commit")
            checkpoint(old)
            tip = old.head
        original = (old_path/"journal.log").read_bytes()
        independent = AuthorityJournal.read(old_path,KEY,trusted_head=tip)
        with patch("dincharya.segmented_journal.SEGMENT_RECORDS",2):
            self.assertEqual(migrate_offline(old_path,self.path,KEY,trusted_head=tip),tip)
            with self.assertRaises(FileExistsError):
                migrate_offline(old_path,self.path,KEY,trusted_head=tip)
            self.assertEqual(AuthorityJournal.checkpoint_head(self.path,KEY),tip)
            self.assertEqual(AuthorityJournal.read(self.path,KEY,trusted_head=tip),independent)
            self.pin.setup(tip)
            with AuthorityJournal.open(self.path,KEY,trusted_head=tip) as writer:
                writer.bind_tip_custodian(self.pin)
                with self.assertRaises(InvalidTransition):
                    reminder(writer,rule,2)
                with self.assertRaises(InvalidTransition):
                    writer.begin("profile_publication",dict(**profile,qualification_sha256="7"*64,authorization_version=1),{})
                with self.assertRaises(JournalError):
                    writer.begin("approval_consumption",dict(proposal_id=str(uuid4()),revision=1,decision="accept"),
                                 dict(request_id=123,receipt_sha256="8"*64))
                self.assertEqual(writer.operation(first["operation_id"])[-1]["evidence"]["outcome"],"sent")
            self.assertEqual((old_path/"journal.log").read_bytes(),original)

    def test_segment_rollover_missing_and_corrupted_history(self):
        # Rollover and corruption assertions do not depend on changes to the host clock.
        with patch("dincharya.segmented_journal.SEGMENT_RECORDS",2), \
                patch("dincharya.segmented_journal.time_ns",return_value=1_800_000_000_000_000_000):
            with self.create() as writer:
                for _ in range(5):
                    checkpoint(writer)
                tip = writer.head
                writer.verify_recovery_history()
                self.assertEqual(writer.authority_snapshot().head,tip)
            self.assertEqual(len(list(self.path.glob("segment-*.log"))),3)
            damaged = self.path/"segment-00000000.log"
            damaged.rename(self.root/"removed")
            with self.assertRaises(JournalError):
                AuthorityJournal.open(self.path,KEY,trusted_head=tip)
            (self.root/"removed").rename(damaged)
            SegmentedJournal.scrub(self.path,KEY,trusted_head=tip,rebuild=True)
            with damaged.open("r+b") as file:
                file.write(b"!")
            with self.assertRaises(AuthenticationError):
                SegmentedJournal.open(self.path,KEY,trusted_head=tip)
            with self.assertRaises(JournalError):
                SegmentedJournal.scrub(self.path,KEY,trusted_head=tip,rebuild=True)

    def test_rejects_backward_clock_and_expired_scrub(self):
        scrubbed = 1_800_000_000_000_000_000
        with patch("dincharya.segmented_journal.time_ns",return_value=scrubbed) as clock:
            with self.create() as writer:
                original_head = writer.head
                for reading in (scrubbed-1,scrubbed+SCRUB_MAX_AGE_NS+1):
                    with self.subTest(reading=reading):
                        clock.return_value = reading
                        with self.assertRaisesRegex(TrustedHeadRequired,"Full authority history scrub is due"):
                            checkpoint(writer)
                        self.assertEqual(writer.head,original_head)
                        self.assertEqual(self.pin.read(),original_head)
                clock.return_value = scrubbed+SCRUB_MAX_AGE_NS
                checkpoint(writer)

    def test_valid_prefix_without_current_independent_pin_is_rejected(self):
        with self.create() as writer:
            checkpoint(writer)
            prefix = writer.head
        old_path = self.root/"valid-prefix"
        shutil.copytree(self.path,old_path)
        SegmentedJournal.scrub(old_path,KEY,trusted_head=prefix,rebuild=True)
        with AuthorityJournal.open(self.path,KEY,trusted_head=prefix) as writer:
            writer.bind_tip_custodian(self.pin)
            checkpoint(writer)
        with self.assertRaises(TrustedHeadError):
            AuthorityJournal.open(old_path,KEY,trusted_head=self.pin.read())

    def test_cache_rebuild_requires_correct_independent_head(self):
        with self.create() as writer:
            item = checkpoint(writer)
            tip = writer.head
        (self.path/INDEX).unlink()
        with self.assertRaises(FileNotFoundError):
            SegmentedJournal.open(self.path,KEY,trusted_head=tip)
        with self.assertRaises(TrustedHeadRequired):
            SegmentedJournal.scrub(self.path,KEY,trusted_head=None,rebuild=True)
        SegmentedJournal.scrub(self.path,KEY,trusted_head=tip,rebuild=True)
        SegmentedJournal.scrub(self.path,KEY,trusted_head=tip)
        with SegmentedJournal.open(self.path,KEY,trusted_head=tip) as writer:
            self.assertEqual(writer.operation(item["operation_id"]),(item,item))

    def move(self, change=lambda number,stamp:stamp.__setitem__(0,stamp[0]+32)):
        """Re-sign the manifest as if written under other file metadata. The real remount is in test_journal_restart."""
        manifest, _ = segmented_journal._read_manifest(self.path,KEY)
        for number,stamp in enumerate([e["stamp"] for e in manifest["segments"]]+[manifest["index_stamp"]]):
            change(number,stamp)
        segmented_journal._write_manifest(self.path,KEY,manifest)
        return (self.path/segmented_journal.MANIFEST).read_bytes()

    def test_new_device_number_is_replayed_and_recorded_only_with_the_independent_head(self):
        with self.create() as writer:
            checkpoint(writer)
            tip = writer.head
        segment = (self.path/"segment-00000000.log").read_bytes()
        moved = self.move()
        self.assertEqual(SegmentedJournal.read(self.path,KEY,trusted_head=tip).head,tip)
        with self.assertRaises(AuthenticationError):
            SegmentedJournal.open(self.path,KEY)
        with patch.object(segmented_journal,"_file_stamp",side_effect=PermissionError):
            self.assertFalse(segmented_journal._device_moved(self.path,segmented_journal._read_manifest(self.path,KEY)[0]))
        self.assertEqual((self.path/segmented_journal.MANIFEST).read_bytes(),moved)
        # An interruption before the manifest is replaced changes nothing; the next start repeats the replay.
        with patch.object(segmented_journal,"_write_manifest",side_effect=OSError), self.assertRaises(OSError):
            SegmentedJournal.open(self.path,KEY,trusted_head=tip)
        self.assertEqual((self.path/segmented_journal.MANIFEST).read_bytes(),moved)
        with SegmentedJournal.open(self.path,KEY,trusted_head=tip) as writer:
            writer.bind_tip_custodian(self.pin)
            self.assertEqual(writer.head,tip)
            checkpoint(writer)
        self.assertEqual((self.path/"segment-00000000.log").read_bytes()[:len(segment)],segment)
        self.move()
        SegmentedJournal.scrub(self.path,KEY,trusted_head=self.pin.read())
        with patch.object(SegmentedJournal,"_scrub_locked",side_effect=AssertionError("no replay is due")):
            SegmentedJournal.open(self.path,KEY,trusted_head=self.pin.read()).close()

    def test_any_other_difference_is_refused_with_or_without_a_new_device_number(self):
        with self.create() as writer:
            checkpoint(writer)
            tip = writer.head
        original = (self.path/segmented_journal.MANIFEST).read_bytes()

        def other(field):
            def change(number, stamp):
                stamp[0] += 32
                stamp[field] += 1
            return change

        def uneven(number, stamp):
            stamp[0] += 32+number

        for change in (other(1),other(3),other(4),uneven):
            with self.subTest(change=change):
                _atomic_write(self.path,segmented_journal.MANIFEST,original)
                moved = self.move(change)
                for action in (SegmentedJournal.open,SegmentedJournal.scrub):
                    with self.assertRaises(AuthenticationError):
                        action(self.path,KEY,trusted_head=tip)
                self.assertEqual((self.path/segmented_journal.MANIFEST).read_bytes(),moved)

    def test_altered_history_or_cache_behind_a_new_device_number_is_refused(self):
        for name in ("segment-00000000.log",INDEX):
            with self.subTest(name=name):
                self.path, self.pin = self.root/("altered-"+name), FileTip(self.root/("custody-"+name))
                with self.create() as writer:
                    checkpoint(writer)
                    tip = writer.head
                if name == INDEX:
                    with sqlite3.connect(self.path/INDEX) as cache:
                        cache.execute("DELETE FROM bucket")
                    cache.close()
                else:
                    with (self.path/name).open("r+b") as file:
                        file.seek(200)
                        file.write(b"!")
                # Even an authenticated stamp for the altered file does not replace the full replay.
                info = os.stat(self.path/name)
                fresh = [info.st_dev+32,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns]
                moved = self.move(lambda number,stamp:stamp.__setitem__(slice(None),
                    fresh if number == (name == INDEX) else [stamp[0]+32,*stamp[1:]]))
                with self.assertRaises(JournalError):
                    SegmentedJournal.open(self.path,KEY,trusted_head=tip)
                self.assertEqual((self.path/segmented_journal.MANIFEST).read_bytes(),moved)

    def test_failed_independent_advance_poisoned_until_review(self):
        with self.create() as writer:
            prefix = writer.head
            with patch.object(self.pin,"advance",return_value=False):
                with self.assertRaises(AppendIndeterminate):
                    checkpoint(writer)
            with self.assertRaises(AppendIndeterminate):
                writer.require_authority_tip()
        with self.assertRaises(TrustedHeadError):
            SegmentedJournal.open(self.path,KEY,trusted_head=prefix)
        self.assertEqual(self.pin.read(),prefix)

    def test_recovery_replays_old_epochs_and_requires_reconciliation(self):
        with self.create() as writer:
            archive = checkpoint(writer)
            prior = reminder(writer,str(uuid4()))
            epoch = str(uuid4())
            writer.renew_epoch(epoch,archive["evidence"]["ciphertext_sha256"],_digest_record(archive))
            evidence = dict(checkpoint_sha256=_digest_record(archive),reconciliation_sha256="5"*64,
                            owner_authorization_sha256="6"*64)
            activate = writer.begin("recovery_activation",dict(recovery_epoch=epoch),evidence)
            with self.assertRaises(InvalidTransition):
                writer.finish(activate["operation_id"],"activate")
            writer.reconcile_earlier(prior["operation_id"],_digest_record(prior),"7"*64)
            writer.finish(activate["operation_id"],"activate")
            writer.verify_recovery_history()
            self.assertEqual(writer.head["authority_epoch"],epoch)

    def test_sigkill_before_and_after_independent_pin_advance(self):
        for boundary in ("before_manifest","before_pin","after_pin"):
            with self.subTest(boundary=boundary):
                self.path = self.root/boundary
                self.pin = FileTip(self.root/(boundary+"-custody"))
                with self.create() as writer:
                    checkpoint(writer)
                    previous = writer.head
                pid = os.fork()
                if pid == 0:
                    try:
                        with SegmentedJournal.open(self.path,KEY,trusted_head=previous) as writer:
                            writer.bind_tip_custodian(self.pin)
                            advance = self.pin.advance

                            def at_pin(expected, updated):
                                if boundary == "after_pin":
                                    if not advance(expected,updated):
                                        os._exit(11)
                                os.kill(os.getpid(),signal.SIGKILL)

                            with patch.object(self.pin,"advance",side_effect=at_pin):
                                if boundary == "before_manifest":
                                    with patch("dincharya.segmented_journal._write_manifest",
                                               side_effect=lambda *_:os.kill(os.getpid(),signal.SIGKILL)):
                                        checkpoint(writer)
                                else:
                                    checkpoint(writer)
                    except Exception:
                        os._exit(12)
                    os._exit(13)
                _, status = os.waitpid(pid,0)
                self.assertTrue(os.WIFSIGNALED(status), status)
                self.assertEqual(os.WTERMSIG(status),signal.SIGKILL)
                if boundary == "after_pin":
                    with AuthorityJournal.open(self.path,KEY,trusted_head=self.pin.read()) as recovered:
                        self.assertEqual(recovered.head["sequence"],previous["sequence"]+1)
                else:
                    self.assertEqual(self.pin.read(),previous)
                    with self.assertRaises(JournalError):
                        AuthorityJournal.open(self.path,KEY,trusted_head=previous)


class ReplayProofTests(unittest.TestCase):
    def test_membership_and_absence_bound_to_separate_root(self):
        with tempfile.TemporaryDirectory() as path:
            file = Path(path)/"proof.sqlite"
            index = ReplayIndex(file,EMPTY_ROOT,create=True)
            self.addCleanup(index.close)
            index.begin()
            index.put("delivery","stable",["sent"])
            index.commit()
            self.assertEqual(index.get("delivery","stable"),["sent"])
            self.assertIsNone(index.get("delivery","missing"))
            index.audit()
            _, pos = index._coordinate("delivery","stable")
            with sqlite3.connect(file) as writer:
                writer.execute("DELETE FROM bucket WHERE pos=?",(pos,))
            with self.assertRaises(AuthenticationError):
                index.get("delivery","stable")
            with self.assertRaises(AuthenticationError):
                index.audit()
