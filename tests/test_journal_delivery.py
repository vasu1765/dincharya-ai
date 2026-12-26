from dataclasses import replace
from pathlib import Path
import os
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from dincharya.authority_journal import AuthorityJournal, InvalidTransition, TrustedHeadRequired
from dincharya.journal_delivery import (Claim, DeliveryEvidence, JournalDelivery, SyntheticTransportVerifier)


class DeliveryFixture:
    def __init__(self, claim):
        self.available, self.state, self.reserved = claim, "pending", {}
        self.finalize_failure = False
        self.reconciled = set()

    def claim(self):
        if self.state != "pending":
            return None
        self.state = "sending"
        return self.available

    def reserve_transport(self, claim, operation, intent_sha256):
        if self.state != "sending" or claim.lease in self.reserved:
            return False
        self.reserved[claim.lease] = operation, intent_sha256
        return True

    def quarantine(self, claim, operation):
        if self.state == "sending":
            self.state = "uncertain"

    def finish(self, claim, operation, outcome, evidence_sha256, evidence):
        if self.finalize_failure:
            raise OSError("injected database finalization failure")
        self.state = "pending" if outcome == "rejected" and claim.number < 5 else outcome
        if self.state == "pending":
            self.available = replace(claim,number=claim.number+1,lease=str(uuid4()))

    def reconcile_sent(self, identity, operation, evidence):
        if operation in self.reconciled:
            return False
        if identity != self.available.identity or self.state not in ("uncertain","pending"):
            raise InvalidTransition("wrong slot or unavailable for reconciliation")
        self.state = "sent"
        self.reconciled.add(operation)
        return True


class JournalDeliveryTests(TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.journal = self.enterContext(AuthorityJournal.create(Path(tmp)/"journal",b"j"*32))
        self.claim = Claim(self.journal.head["authority_epoch"],str(uuid4()),"2027-03-02T01:00:00Z",
                           5,str(uuid4()),1)
        self.store = DeliveryFixture(self.claim)
        self.verifier = SyntheticTransportVerifier(b"r"*32)
        self.sent, self.outcome = [], "sent"
        self.worker = JournalDelivery(self.journal,self.store,self.send,self.verifier)

    def send(self, claim, operation):
        self.assertEqual(self.journal.operation(operation)[-1]["phase"],"intent")
        self.assertIn(claim.lease,self.store.reserved)
        payload = b"invented receipt"
        evidence = DeliveryEvidence(self.outcome,payload,self.verifier.tag(claim,operation,self.outcome,payload))
        self.sent.append((operation,evidence))
        return evidence

    def test_restart_and_rollback_do_not_resend_and_exact_receipt_can_reconcile(self):
        self.store.finalize_failure = True
        with self.assertRaises(OSError):
            self.worker.run_once()
        self.assertEqual(self.store.state,"uncertain")
        operation, evidence = self.sent[0]
        self.assertEqual(self.journal.operation(operation)[1]["evidence"]["outcome"],"sent")
        # Roll back the simulated database to a pending slot. A new lease still
        # cannot pass the durable identity check in the reopened journal.
        self.journal.close()
        reopened = self.enterContext(AuthorityJournal.open(self.journal._root,b"j"*32,
                                                            trusted_head=self.journal.head))
        self.store = DeliveryFixture(replace(self.claim,lease=str(uuid4())))
        self.worker = JournalDelivery(reopened,self.store,self.send,self.verifier)
        with self.assertRaises(InvalidTransition):
            self.worker.run_once()
        self.assertEqual(len(self.sent),1)
        with self.assertRaises(InvalidTransition):
            self.worker.reconcile_sent(operation,replace(evidence,payload=b"wrong"))
        self.assertTrue(self.worker.reconcile_sent(operation,evidence))
        self.assertFalse(self.worker.reconcile_sent(operation,evidence))
        self.assertEqual(len(self.sent),1)

    def test_fsync_error_leaves_zero_transport_calls(self):
        with patch.object(self.journal,"begin",side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.worker.run_once()
        self.assertEqual(self.sent,[])
        self.assertEqual(self.store.state,"uncertain")

    def test_database_reservation_failure_leaves_unresolved_intent(self):
        with patch.object(self.store,"reserve_transport",return_value=False):
            with self.assertRaises(InvalidTransition):
                self.worker.run_once()
        self.assertEqual(self.sent,[])
        self.assertEqual(self.journal.head["sequence"],1)
        self.assertEqual(self.store.state,"uncertain")

    def test_bad_transport_response_is_uncertain(self):
        self.worker.transport = lambda *_: DeliveryEvidence("sent",b"invented","0"*64)
        self.assertEqual(self.worker.run_once(),"uncertain")
        self.assertIsNone(self.worker.run_once())
        self.assertEqual(self.store.state,"uncertain")

    def test_final_journal_failure_leaves_intent_and_quarantine(self):
        with patch.object(self.journal,"reminder_outcome",side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.worker.run_once()
        self.assertEqual(len(self.sent),1)
        self.assertEqual(self.store.state,"uncertain")
        with self.assertRaises(InvalidTransition):
            self.worker.reconcile_sent(*self.sent[0])

    def test_definite_rejection_is_only_bounded_retry_path(self):
        self.outcome = "rejected"
        for _ in range(5):
            self.assertEqual(self.worker.run_once(),"rejected")
        self.assertIsNone(self.worker.run_once())
        self.assertEqual(len(self.sent),5)
        self.assertEqual(len(self.store.reserved),5)

    def test_sigkill_after_fake_transport_before_final_journal_record(self):
        witness = self.journal._root.parent / "transport-fixture"
        identity = self.claim
        root = self.journal._root
        tip = self.journal.head
        self.journal.close()
        child = f"""
import os, signal
from pathlib import Path
from dincharya.authority_journal import AuthorityJournal
from dincharya.journal_delivery import Claim, JournalDelivery, SyntheticTransportVerifier
from test_journal_delivery import DeliveryFixture
journal = AuthorityJournal.open({str(root)!r}, b"j"*32, trusted_head={tip!r})
claim = {identity!r}
def fake_transport(claim, operation):
    with Path({str(witness)!r}).open("xb") as output:
        output.write(operation.encode("ascii"))
        output.flush()
        os.fsync(output.fileno())
    os.kill(os.getpid(), signal.SIGKILL)
JournalDelivery(journal, DeliveryFixture(claim), fake_transport, SyntheticTransportVerifier(b"r"*32)).run_once()
"""
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).parent.parent)+":"+str(Path(__file__).parent))
        result = subprocess.run([sys.executable,"-B","-c",child],env=env,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,-signal.SIGKILL,result.stderr)
        operation = witness.read_text()
        with AuthorityJournal.open(root,b"j"*32) as reopened:
            self.assertEqual(reopened.operation(operation)[-1]["phase"],"intent")
            rollback = DeliveryFixture(replace(identity,lease=str(uuid4())))
            worker = JournalDelivery(reopened,rollback,self.send,self.verifier)
            with self.assertRaises(TrustedHeadRequired):
                worker.run_once()
            self.assertEqual(rollback.state,"pending")
            self.assertEqual(self.sent,[])
