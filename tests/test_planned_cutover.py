from hashlib import sha256
import os
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from dincharya.authority_journal import InvalidTransition, _atomic_write, canonical
from dincharya.operational_custody import FileHeadCustody
from dincharya.planned_cutover import plan_bytes
from dincharya.segmented_journal import SegmentedJournal


class PlannedCutoverTests(unittest.TestCase):
    def test_pending_cutover_fences_history_and_commit_survives_scrub(self):
        with tempfile.TemporaryDirectory() as scratch:
            root=Path(scratch)
            tip_path=root/"tip"
            tip_path.mkdir(mode=0o700)
            _atomic_write(tip_path,"custody.lock",b"")
            key=os.urandom(32)
            operation=str(uuid4())
            journal_root=root/"journal"
            with SegmentedJournal.create(journal_root,key) as journal:
                _atomic_write(tip_path,"head.json",canonical(journal.head))
                tip=FileHeadCustody(tip_path)
                journal.bind_tip_custodian(tip)
                obj={"plan_sha256":"a"*64}
                evidence=dict(archive_sha256="b"*64,history_sha256="c"*64,approval_sha256="d"*64)
                journal.begin("planned_cutover",obj,evidence,operation_id=operation)
                self.assertEqual(journal.cutover_state(),(operation,None))
                with self.assertRaises(InvalidTransition):
                    journal.checkpoint(str(uuid4()),"e"*64,"f"*64)
                journal.finish(operation,"commit")
                aborted=str(uuid4())
                journal.begin("planned_cutover",obj,evidence,operation_id=aborted)
                journal.finish(aborted,"abort")
                self.assertEqual(journal.cutover_state(),(None,operation))
            SegmentedJournal.scrub(journal_root,key,trusted_head=tip.read())
            with SegmentedJournal.open(journal_root,key,trusted_head=tip.read()) as reopened:
                reopened.bind_tip_custodian(tip)
                self.assertEqual(reopened.cutover_state(),(None,operation))

    def test_manifest_binds_identity_window_and_exact_bytes(self):
        revision="a"*40
        baseline=dict(owner=101,bot=102,history_sha256="c"*64)
        proof=canonical(dict(archive_sha256="b"*64,history_sha256="c"*64,restored=True))
        values=dict(owner=101,bot=102,revision=revision,host="Acer",bot_username="FixtureBot",
                    profile="daily",start=1796500000,end=1797104800,commands=[])
        raw=canonical(values)
        expires=values["start"]-1
        plan=plan_bytes(baseline,raw,revision,"Acer","b"*64,proof,expires,clock=lambda:expires-1)
        self.assertIn(sha256(raw).hexdigest().encode(),plan)
        for changed in (dict(owner=103),dict(end=values["end"]+1)):
            with self.subTest(changed=changed),self.assertRaises(InvalidTransition):
                plan_bytes(baseline,canonical(values|changed),revision,"Acer","b"*64,proof,expires,clock=lambda:expires-1)
        with self.assertRaises(InvalidTransition):
            plan_bytes(baseline,raw,revision,"Acer","b"*64,proof,expires,clock=lambda:expires)
