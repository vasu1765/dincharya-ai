from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from dincharya.authority_journal import AuthorityJournal, InvalidTransition
from dincharya.recovery_activation import plan_review


class ActivationHistoryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root/"journal"
        self.key = b"a"*32
        self.archive, self.db = "1"*64, "2"*64
        with AuthorityJournal.create(self.path,self.key) as journal:
            journal.checkpoint(str(uuid4()),self.db,self.archive)
            self.checkpoint = journal.head
            journal.renew_epoch(str(uuid4()),self.archive,self.checkpoint["record_digest"])
            self.tip = journal.head

    def review(self, **changes):
        args = dict(path=self.path,key=self.key,checkpoint_head=self.checkpoint,
                    archive_sha256=self.archive,database_head_sha256=self.db,trusted_tip=self.tip)
        return plan_review(**(args | changes))

    def test_review_bound_to_exact_epoch_and_generation(self):
        result = self.review()
        self.assertEqual(result["epoch"],self.tip["authority_epoch"])
        self.assertEqual(result["generation"],2)
        self.assertEqual(result["tip_sha256"],self.tip["record_digest"])
        self.assertEqual(result["archive_sha256"],self.archive)

    def test_missing_checkpoint_only_divergent_and_wrong_archive_reject(self):
        fork = self.root/"fork"
        with AuthorityJournal.create(fork,self.key,stream_id=self.tip["stream_id"],
                                      authority_epoch=self.checkpoint["authority_epoch"]) as journal:
            journal.checkpoint(str(uuid4()),self.db,self.archive)
            journal.renew_epoch(str(uuid4()),self.archive,journal.head["record_digest"])
            fork_tip = journal.head
        for changes in (dict(path=None),dict(checkpoint_head=None),dict(trusted_tip=None),
                        dict(trusted_tip=self.checkpoint),dict(trusted_tip=fork_tip),
                        dict(archive_sha256="0"*64),dict(database_head_sha256="0"*64)):
            with self.subTest(changes=changes), self.assertRaisesRegex(InvalidTransition,"Exact independent"):
                self.review(**changes)
