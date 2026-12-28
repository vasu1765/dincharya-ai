"""Journal-first delivery coordinator with separately bound receipt evidence."""
from dataclasses import dataclass
from hashlib import sha256
import hmac
from typing import Callable, Protocol
from uuid import uuid4

from dincharya.authority_journal import InvalidTransition, canonical, record_bytes


@dataclass(frozen=True, slots=True)
class Claim:
    epoch: str
    rule_id: str
    occurrence_start: str
    offset_minutes: int
    lease: str
    number: int

    @property
    def identity(self):
        return self.rule_id, self.occurrence_start, self.offset_minutes

    def journal_object(self):
        return dict(rule_id=self.rule_id, occurrence_start=self.occurrence_start,
                    offset_minutes=self.offset_minutes, attempt_lease=self.lease, attempt_number=self.number)


@dataclass(frozen=True, slots=True)
class DeliveryEvidence:
    """Authenticated result. Raw receipt bytes stay with separate evidence custody."""
    outcome: str
    payload: bytes
    tag: str


class NotSent(RuntimeError):
    """The message certainly never left for Telegram. The cause, if any, says why."""


class DeliveryStore(Protocol):
    def claim(self) -> Claim | None: ...
    def reserve_transport(self, claim: Claim, operation: str, intent_sha256: str) -> bool: ...
    def finish(self, claim: Claim, operation: str, outcome: str, evidence_sha256: str,
               evidence: DeliveryEvidence | None) -> None: ...
    def quarantine(self, claim: Claim, operation: str) -> None: ...
    def reconcile_sent(self, identity: tuple, operation: str, evidence: DeliveryEvidence) -> bool: ...


class SyntheticTransportVerifier:
    """Synthetic HMAC oracle for fake transport only. No live receipt handling."""

    def __init__(self, key: bytes):
        if type(key) is not bytes or len(key) != 32:
            raise ValueError("Synthetic verifier requires an ephemeral 32-byte key")
        self._key = key

    def authenticate(self, claim, operation, evidence):
        if (not isinstance(evidence, DeliveryEvidence) or evidence.outcome not in ("sent","rejected")
                or type(evidence.payload) is not bytes or not 1 <= len(evidence.payload) <= 4096
                or type(evidence.tag) is not str or not evidence.tag.isascii()):
            return False
        return hmac.compare_digest(evidence.tag, self.tag(claim, operation, evidence.outcome, evidence.payload))

    def tag(self, claim, operation, outcome, payload):
        binding = canonical(dict(operation=operation, epoch=claim.epoch, claim=claim.journal_object(),
                                 outcome=outcome, payload_sha256=sha256(payload).hexdigest()))
        return hmac.new(self._key, b"synthetic-transport-v1\0"+binding, "sha256").hexdigest()


def evidence_digest(evidence):
    return sha256(canonical(dict(outcome=evidence.outcome, tag=evidence.tag,
                                payload_sha256=sha256(evidence.payload).hexdigest()))).hexdigest()


class JournalDelivery:
    """Coordinate one new claim; prior intents never run through the transport."""

    def __init__(self, journal, store: DeliveryStore, transport: Callable, verifier, *, retry_unsent=False):
        if not callable(transport) or not callable(getattr(verifier,"authenticate",None)):
            raise ValueError("Transport and receipt verifier are required")
        self.journal, self.store, self.transport, self.verifier = journal, store, transport, verifier
        self.retry_unsent = retry_unsent        # record NotSent as a definite rejection, so a later attempt is allowed
        self.failure = None                     # what the transport of the last run raised

    def run_once(self):
        self.journal.require_authority_tip()
        claim = self.store.claim()
        if claim is None:
            return None
        operation = str(uuid4())
        if claim.epoch != self.journal.head["authority_epoch"]:
            self.store.quarantine(claim, operation)
            raise InvalidTransition("Leased reminder has a different authority epoch")
        try:
            intent = self.journal.begin("reminder",claim.journal_object(),{},operation_id=operation)
            if not self.store.reserve_transport(claim,operation,sha256(record_bytes(intent)).hexdigest()):
                raise InvalidTransition("Transport reservation denied")
        except Exception:
            self.store.quarantine(claim, operation)
            raise

        self.failure, unsent = None, False
        # A failure at or after this boundary leaves a consumed reservation.
        # Process death must be handled by inspection, never by replaying this method on that lease.
        try:
            self.journal.require_authority_tip()
            result = self.transport(claim, operation)
            valid = self.verifier.authenticate(claim, operation, result)
        except Exception as error:
            valid, self.failure = False, error
            unsent = self.retry_unsent and isinstance(error, NotSent)
        outcome = result.outcome if valid else "rejected" if unsent else "uncertain"
        receipt_sha = evidence_digest(result) if valid else sha256(
            canonical(dict(operation=operation, outcome=outcome))).hexdigest()
        try:
            self.journal.reminder_outcome(operation,outcome,receipt_sha)
            self.store.finish(claim,operation,outcome,receipt_sha,result if valid else None)
        except Exception:
            self.store.quarantine(claim,operation)
            raise
        return outcome

    def reconcile_sent(self, operation, evidence: DeliveryEvidence):
        """Reconcile a journaled sent result using separately retained evidence."""
        claim, _ = self.verified_sent(operation, evidence)
        return self.store.reconcile_sent(claim.identity,operation,evidence)

    def verified_sent(self, operation, evidence: DeliveryEvidence):
        self.journal.require_authority_tip()
        intent, outcome = self.journal.operation(operation)
        if intent["event"] != "reminder" or outcome["phase"] != "outcome" \
                or outcome["evidence"]["outcome"] != "sent":
            raise InvalidTransition("No independently reconcilable sent outcome")
        obj = intent["object"]
        claim = Claim(intent["authority_epoch"],obj["rule_id"],obj["occurrence_start"],
                      obj["offset_minutes"],obj["attempt_lease"],obj["attempt_number"])
        if (not self.verifier.authenticate(claim,operation,evidence) or evidence.outcome != "sent"
                or evidence_digest(evidence) != outcome["evidence"]["receipt_sha256"]):
            raise InvalidTransition("Receipt does not match the durable sent outcome")
        return claim, outcome
