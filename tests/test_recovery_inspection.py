from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

from dincharya.authority_journal import AuthorityJournal, canonical, record_bytes
from dincharya.recovery_inspection import inspect_recovery


class RecoveryInspectionTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))/"journal"
        self.key = b"x"*32
        self.archive = "1"*64
        self.db = "2"*64
        with AuthorityJournal.create(self.root,self.key) as journal:
            journal.checkpoint(str(uuid4()),self.db,self.archive)
            self.checkpoint = journal.head
            withdrawal = journal.begin("profile_withdrawal",{"profile_sha256":"3"*64},{"reason_sha256":"4"*64})
            journal.finish(withdrawal["operation_id"],"commit")
            self.delivery(journal,0,"sent")
            self.delivery(journal,15,None)
            self.tip = journal.head

    def delivery(self,journal,offset,outcome):
        obj = dict(rule_id=str(uuid4()),occurrence_start="2027-03-02T07:00:00Z",
                   offset_minutes=offset,attempt_lease=str(uuid4()),attempt_number=1)
        intent = journal.begin("reminder",obj,{})
        if outcome:
            journal.reminder_outcome(intent["operation_id"],outcome,"5"*64)

    def report(self, **overrides):
        kwargs = dict(path=self.root,key=self.key,checkpoint_head=self.checkpoint,
                      archive_sha256=self.archive,database_head_sha256=self.db,trusted_tip=self.tip)
        return inspect_recovery(**(kwargs | overrides))

    def test_exact_tip_reports_positive_evidence_and_unresolved_without_activation(self):
        status = self.report()
        self.assertEqual(status.history_status,"trusted_tip_match")
        self.assertEqual(status.negative_profiles,("3"*64,))
        self.assertEqual(len(status.final_deliveries),1)
        self.assertEqual(len(status.quarantined_reminders),1)
        self.assertTrue(status.future_schedules_require_fresh_approval)
        self.assertIn("activation_review_required",status.blockers)

    def test_checkpoint_only_and_suffix_never_prove_current_history(self):
        self.assertEqual(self.report(trusted_tip=None).history_status,"authenticated_suffix")
        first = AuthorityJournal.read(self.root,self.key).records[0]
        (self.root/"journal.log").write_bytes(record_bytes(first))
        (self.root/"head.json").write_bytes(canonical(self.checkpoint))
        self.assertEqual(self.report().blockers,("trusted_head_mismatch",))
        prefix = self.report(trusted_tip=None)
        self.assertEqual(prefix.history_status,"checkpoint_only")
        self.assertIn("tip_not_independently_proven",prefix.blockers)
        self.assertEqual(prefix.final_deliveries,())

    def test_missing_and_wrong_archive_or_database_head_are_fenced(self):
        self.assertEqual(self.report(path=None).blockers,("missing_history",))
        self.assertEqual(self.report(checkpoint_head=None).blockers,("trusted_head_required",))
        for changes,code in ((dict(archive_sha256="0"*64),"archive_mismatch"),
                              (dict(database_head_sha256="0"*64),"database_operation_head_mismatch")):
            r = self.report(**changes)
            self.assertIn(code,r.blockers)
            self.assertEqual(r.final_deliveries,())

    def test_reconciliation_requires_verified_renewal_and_negative_only_binding(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from dincharya.authority_journal import InvalidTransition
        from dincharya.recovery_inspection import reconcile_withdrawals

        class Attestor:
            autocommit = True
            info = SimpleNamespace(transaction_status=0)

            def __init__(self):
                self.calls = []

            def transaction(self):
                return nullcontext()

            def execute(self, statement, values):
                self.calls.append((statement, values))
                return SimpleNamespace(fetchone=lambda:(True,))

        attestor = Attestor()
        kwargs = dict(checkpoint_head=self.checkpoint,archive_sha256=self.archive,
                      database_head_sha256=self.db,trusted_tip=self.tip)
        with self.assertRaisesRegex(InvalidTransition,"renewed journal"):
            reconcile_withdrawals(attestor,self.root,self.key,**kwargs)
        self.assertEqual(attestor.calls,[])
        epoch = str(uuid4())
        with AuthorityJournal.open(self.root,self.key,trusted_head=self.tip) as journal:
            journal.renew_epoch(epoch,self.archive,self.checkpoint["record_digest"])
            kwargs["trusted_tip"] = journal.head
        self.assertEqual(reconcile_withdrawals(attestor,self.root,self.key,**kwargs),1)
        self.assertEqual(len(attestor.calls),1)
        statement, values = attestor.calls[0]
        self.assertIn("beta.attest_recovery_withdrawal",statement)
        self.assertEqual(values[:3],(epoch,self.checkpoint["authority_epoch"],"3"*64))
