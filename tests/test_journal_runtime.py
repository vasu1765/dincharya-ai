from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from dincharya.authority_journal import AppendIndeterminate, AuthorityJournal, InvalidTransition, TrustedHeadError
from dincharya.journal_runtime import RuntimeCustody, bind_runtime
from dincharya.recovery_activation import activate


class Tip:
    def __init__(self, head):
        self.head = head

    def read(self):
        return self.head.copy()

    def advance(self, previous, current):
        if self.head != previous:
            return False
        self.head = current.copy()
        return True


class RuntimeTests(TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        path = Path(self.stack.enter_context(TemporaryDirectory())) / "journal"
        self.key = b"x" * 32
        self.journal = self.stack.enter_context(AuthorityJournal.create(path,self.key))
        self.tip = Tip(self.journal.head)
        self.path = path

    def append(self, **kwargs):
        return self.journal.begin("profile_withdrawal",dict(profile_sha256="1"*64),
                                  dict(reason_sha256="2"*64),**kwargs)

    def test_independent_pin_moves_before_returning_new_authority(self):
        self.journal.bind_tip_custodian(self.tip)
        start = self.tip.read()
        operation = self.append(expected_tip=start["record_digest"])
        self.assertEqual(self.tip.read(),self.journal.head)
        self.assertEqual(self.tip.read()["sequence"],start["sequence"]+1)
        with self.assertRaises(TrustedHeadError):
            self.journal.finish(operation["operation_id"],"commit",expected_tip=start["record_digest"])
        self.assertEqual(self.tip.read()["sequence"],start["sequence"]+1)

    def test_append_without_confirmed_independent_pin_poisons_writer(self):
        self.journal.bind_tip_custodian(self.tip)
        start = self.tip.read()
        self.tip.advance = lambda *_: False
        with self.assertRaises(AppendIndeterminate):
            self.append()
        with self.assertRaises(AppendIndeterminate):
            self.journal.require_authority_tip()
        self.journal.close()
        with self.assertRaises(TrustedHeadError):
            AuthorityJournal.open(self.path,self.key,trusted_head=start)
        self.assertEqual(AuthorityJournal.local_head(self.path,self.key)["sequence"],start["sequence"]+1)

    def test_missing_or_wrong_runtime_configuration_stops_before_backend_operations(self):
        gateway,worker,attestor,operator = (Mock(autocommit=True,info=SimpleNamespace(transaction_status=0))
                                            for _ in range(4))
        gateway.execute.return_value.fetchone.return_value = (True,)
        with self.assertRaises(InvalidTransition):
            bind_runtime(gateway,worker,None)
        worker.execute.assert_not_called()
        attestor.execute.assert_not_called()

        custody = RuntimeCustody(self.journal,self.tip,attestor,attestor,Mock())
        with self.assertRaises(InvalidTransition):
            custody.bind(gateway,worker)

        epoch = self.journal.head["authority_epoch"]
        for role,conn in (("personal_gateway",gateway),("personal_worker",worker),
                          ("personal_journal_attestor",attestor),("personal_operator",operator)):
            conn.execute.return_value.fetchone.return_value = (
                "dincharya_personal_candidate",role,role,epoch,"fixture",None,None)
        operator.execute.return_value.fetchone.return_value = (
            "dincharya_personal_candidate","personal_operator","personal_attacker",epoch,"fixture",None,None)
        custody = RuntimeCustody(self.journal,self.tip,attestor,operator,Mock())
        with self.assertRaises(InvalidTransition):
            custody.bind(gateway,worker)

    def test_prejournal_runtime_retains_legacy_entry_point(self):
        gateway = Mock(autocommit=True,info=SimpleNamespace(transaction_status=0))
        gateway.execute.return_value.fetchone.return_value = (False,)
        self.assertIsNone(bind_runtime(gateway,None,None))

    def test_activation_commit_requires_the_exact_independent_tip(self):
        self.journal.bind_tip_custodian(self.tip)
        head = self.tip.read()
        operator = Mock(autocommit=True,info=SimpleNamespace(transaction_status=0))
        old = (head["authority_epoch"],head["recovery_generation"],head["record_digest"],"a"*64)
        self.append()
        with self.assertRaises(TrustedHeadError):
            activate(self.journal,operator,old)
        operator.execute.assert_not_called()
        head = self.tip.read()
        current = (*old[:2],head["record_digest"],old[3])
        operator.execute.return_value.fetchone.return_value = (True,)
        self.assertTrue(activate(self.journal,operator,current))
        operator.execute.assert_called_once()
