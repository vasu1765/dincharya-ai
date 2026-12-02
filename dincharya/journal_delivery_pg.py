"""Scoped PostgreSQL port for recorded synthetic transports only."""
import json
from datetime import timezone

from dincharya.authority_journal import InvalidTransition
from dincharya.journal_delivery import Claim
from dincharya.journal_operations import _idle


class SyntheticPostgresDelivery:
    def __init__(self, attestor, worker):
        if attestor is worker:
            raise ValueError("Delivery attestor must use a separate connection")
        self.attestor, self.worker = attestor, worker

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
            raise InvalidTransition("Synthetic occurrence start must be a whole second")
        return Claim(str(ep),str(rule),instant.strftime("%Y-%m-%dT%H:%M:%SZ"),offset,str(lease),attempt)

    def reserve_transport(self, claim, operation, intent_sha256):
        return self._query(self.attestor,"SELECT beta.journal_test_reserve(%s,%s,%s,%s,%s,%s,%s,%s)",
                           operation,claim.epoch,claim.rule_id,claim.occurrence_start,
                           claim.offset_minutes,claim.lease,claim.number,intent_sha256)[0]

    def finish(self, claim, operation, outcome, evidence_sha256, evidence):
        chat = message = None
        if outcome == "sent":
            # The coordinator has verified the synthetic signature before entry.
            receipt = json.loads(evidence.payload)
            if (type(receipt) is not dict or set(receipt) != {"chat","message"}
                    or any(type(receipt[key]) is not int or receipt[key]<=0 for key in receipt)):
                raise InvalidTransition("Invalid synthetic paired receipt")
            chat,message = receipt["chat"],receipt["message"]
        self._query(self.attestor,"SELECT beta.journal_test_attest_outcome(%s,%s,%s,%s,%s,%s)",
                    operation,claim.epoch,outcome,evidence_sha256,chat,message)
        if self._query(self.worker,"SELECT beta.journal_test_finish(%s)",operation) != (True,):
            raise InvalidTransition("Synthetic delivery finalization failed")

    def quarantine(self, claim, operation):
        return self._query(self.worker,"SELECT beta.journal_test_quarantine(%s,%s)",claim.epoch,claim.lease)[0]

    def reconcile_sent(self, identity, operation, evidence):
        raise InvalidTransition("Restore reconciliation requires the existing reviewed receipt permit path")
