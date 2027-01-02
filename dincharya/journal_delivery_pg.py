"""Scoped PostgreSQL port for journaled claims and reviewed receipts."""
import json
from datetime import timezone

from dincharya.authority_journal import InvalidTransition
from dincharya.journal_delivery import Claim
from dincharya.journal_operations import _idle


class PostgresJournalDelivery:
    def __init__(self, attestor, worker):
        if attestor is worker:
            raise ValueError("Delivery attestor must use a separate connection")
        self.attestor, self.worker, self.phone = attestor, worker, None

    def _query(self, connection, statement, *args):
        _idle(connection)
        return connection.execute(statement,args).fetchone()

    def claim(self):
        row = self._query(self.worker,"SELECT * FROM beta.journal_test_claim()")
        if row is None:
            return None
        ep,rule,start,offset,lease,attempt = row
        instant = start.astimezone(timezone.utc)
        if instant.microsecond:
            raise InvalidTransition("Journaled occurrence start must be a whole second")
        return Claim(str(ep),str(rule),instant.strftime("%Y-%m-%dT%H:%M:%SZ"),offset,str(lease),attempt)

    def reserve_transport(self, claim, operation, intent_sha256):
        return self._query(self.attestor,"SELECT beta.journal_test_reserve(%s,%s,%s,%s,%s,%s,%s,%s)",
                           operation,claim.epoch,claim.rule_id,claim.occurrence_start,
                           claim.offset_minutes,claim.lease,claim.number,intent_sha256)[0]

    def body(self, claim):
        return self._query(self.worker,"SELECT * FROM beta.journal_reminder_body(%s,%s,%s,%s,%s)",
                           claim.epoch,*claim.identity,claim.lease)

    def study(self, claim):
        """(session, topic title) when this reminder belongs to a study plan. Needs the learning schema."""
        return self._query(self.worker,"SELECT * FROM adhyayan.open_session(%s,%s,%s)",claim.epoch,claim.rule_id,claim.occurrence_start)

    def backup(self, claim):
        """True when the phone was asked first and did not confirm this reminder (e0051)."""
        if self.phone is None:
            self.phone = self._query(self.worker,"SELECT to_regprocedure('beta.phone_backup(uuid)') IS NOT NULL")[0]
        return self.phone and self._query(self.worker,"SELECT beta.phone_backup(%s)",claim.lease)[0]

    def finish(self, claim, operation, outcome, evidence_sha256, evidence):
        chat = message = None
        if outcome == "sent":
            # The coordinator has authenticated the receipt before entry.
            receipt = json.loads(evidence.payload)
            if (type(receipt) is not dict or set(receipt) != {"chat","message"}
                    or any(type(receipt[key]) is not int or receipt[key]<=0 for key in receipt)):
                raise InvalidTransition("Invalid paired receipt")
            chat,message = receipt["chat"],receipt["message"]
        self._query(self.attestor,"SELECT beta.journal_test_attest_outcome(%s,%s,%s,%s,%s,%s)",
                    operation,claim.epoch,outcome,evidence_sha256,chat,message)
        if self._query(self.worker,"SELECT beta.journal_test_finish(%s)",operation) != (True,):
            raise InvalidTransition("Journaled delivery finalization failed")

    def quarantine(self, claim, operation):
        return self._query(self.worker,"SELECT beta.journal_test_quarantine(%s,%s)",claim.epoch,claim.lease)[0]

    def reconcile_sent(self, identity, operation, evidence):
        raise InvalidTransition("Restore reconciliation requires the existing reviewed receipt permit path")


SyntheticPostgresDelivery = PostgresJournalDelivery


class ReviewedPostgresReceipt:
    """A separately reviewed permit may settle one historical receipt while fenced."""

    def __init__(self, journal, attestor, operator):
        if attestor is operator:
            raise ValueError("Recovery witness and operator require separate connections")
        self.journal, self.attestor, self.operator = journal, attestor, operator

    def attest(self, delivery, operation, evidence):
        from hashlib import sha256
        from dincharya.authority_journal import record_bytes
        from dincharya.journal_delivery import evidence_digest

        if delivery.journal is not self.journal:
            raise InvalidTransition("Receipt verifier uses a different journal")
        claim, outcome = delivery.verified_sent(operation, evidence)
        receipt = json.loads(evidence.payload)
        if (type(receipt) is not dict or set(receipt) != {"chat","message"}
                or any(type(receipt[k]) is not int or receipt[k]<=0 for k in receipt)):
            raise InvalidTransition("Invalid synthetic paired receipt")
        _idle(self.attestor)
        with self.journal.hold_authority_tip() as head:
            return self.attestor.execute(
                "SELECT beta.attest_recovery_receipt(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (operation,head["authority_epoch"],*claim.identity,head["record_digest"],
                 sha256(record_bytes(outcome)).hexdigest(),evidence_digest(evidence),
                 receipt["chat"],receipt["message"])).fetchone()[0]

    def review(self, permit, operation, binding, review_digest, expires):
        _idle(self.operator)
        with self.journal.hold_authority_tip() as head:
            self.operator.execute("SELECT beta.review_recovery_receipt(%s,%s,%s,%s,%s,%s)",
                                  (permit,operation,head["authority_epoch"],binding,review_digest,expires))

    def consume(self, permit, delivery, operation, evidence):
        from dincharya.journal_delivery import evidence_digest

        if delivery.journal is not self.journal:
            raise InvalidTransition("Receipt verifier uses a different journal")
        claim, _ = delivery.verified_sent(operation,evidence)
        _idle(self.operator)
        with self.journal.hold_authority_tip() as head:
            return self.operator.execute("SELECT beta.apply_recovery_receipt(%s,%s,%s,%s,%s,%s,%s,%s)",
                                         (permit,operation,head["authority_epoch"],*claim.identity,
                                          head["record_digest"],evidence_digest(evidence))).fetchone()[0]
