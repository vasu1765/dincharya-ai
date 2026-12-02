from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from dincharya.authority_journal import AuthorityJournal, InvalidTransition, TrustedHeadRequired
from dincharya.journal_operations import JournalOperations


class FakePostgres:
    autocommit = True
    info = SimpleNamespace(transaction_status=0)

    def __init__(self, markers, trace, fail=False):
        self.markers, self.trace, self.fail = markers, trace, fail
        self.pending = None

    @contextmanager
    def transaction(self):
        try:
            yield
        except Exception:
            self.pending = None
            raise
        else:
            self.markers[self.pending] = "withdrawn"
            self.trace.append("committed")

    def execute(self, sql, params):
        if "attest_journal" in sql:
            self.trace.append("attested")
            return None
        if "journal_operation_outcome" in sql:
            self.trace.append("marker_lookup")
            result = self.markers.get(params[0])
        else:
            self.trace.append("mutation")
            self.pending = params[0]
            if self.fail:
                raise OSError("injected failure before commit")
            result = True
        return SimpleNamespace(fetchone=lambda:(result,))


class OperationTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.journal = self.enterContext(AuthorityJournal.create(Path(root)/"journal", b"s"*32))
        self.trace, self.markers = [], {}
        self.attestor = FakePostgres(self.markers,self.trace)
        self.session = FakePostgres(self.markers,self.trace)
        self.ops = JournalOperations(self.journal,self.attestor,self.session)
        self.operation = str(uuid4())

    def run_operation(self):
        return self.ops.execute("profile_withdrawal",{"profile_sha256":"1"*64},
                                {"reason_sha256":"2"*64},("1"*64,"2"*64),
                                operation_id=self.operation)

    def test_durable_order_and_idempotent_reconciliation(self):
        with patch.object(self.journal,"begin",wraps=self.journal.begin) as begin, \
                patch.object(self.journal,"finish",wraps=self.journal.finish) as finish:
            def attest(sql,params):
                self.assertEqual(self.journal.operation(self.operation)[-1]["phase"],"intent")
                return attestor(sql,params)
            attestor = self.attestor.execute
            with patch.object(self.attestor,"execute",side_effect=attest):
                self.assertEqual(self.run_operation(),(True,))
            self.assertEqual(self.trace,["attested","mutation","committed","marker_lookup"])
            self.assertEqual((begin.call_count,finish.call_count),(1,1))
        self.assertEqual(self.ops.reconcile_committed(self.operation),"withdrawn")
        self.assertEqual(self.trace.count("mutation"),1)

    def test_filesystem_failure_before_database_fences(self):
        with patch.object(self.journal,"begin",side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.run_operation()
        self.assertEqual(self.trace,[])

    def test_database_error_leaves_unresolved_and_no_marker(self):
        self.session.fail=True
        with self.assertRaises(OSError):
            self.run_operation()
        self.assertEqual(self.markers,{})
        self.assertIsNone(self.ops.reconcile_committed(self.operation))
        self.assertEqual(self.journal.operation(self.operation)[-1]["phase"],"intent")

    def test_database_commit_before_journal_finalization(self):
        with patch.object(self.journal,"finish",side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.run_operation()
        self.assertEqual(self.journal.operation(self.operation)[-1]["phase"],"intent")
        self.assertEqual(self.ops.reconcile_committed(self.operation),"withdrawn")
        self.assertEqual(self.journal.operation(self.operation)[-1]["phase"],"commit")
        self.markers.clear()
        with self.assertRaisesRegex(InvalidTransition,"no matching database marker"):
            self.ops.reconcile_committed(self.operation)

    def test_existing_application_transaction_rejects(self):
        self.session.autocommit=False
        with self.assertRaisesRegex(ValueError,"idle autocommit"):
            self.run_operation()
        self.assertEqual(self.journal.head["sequence"],0)


    def test_local_authenticated_head_does_not_authorize_db_changes(self):
        path = self.journal._root
        self.journal.close()
        with AuthorityJournal.open(path,b"s"*32) as local:
            self.ops = JournalOperations(local,self.attestor,self.session)
            with self.assertRaises(TrustedHeadRequired):
                self.run_operation()
        self.assertEqual(self.trace,[])
