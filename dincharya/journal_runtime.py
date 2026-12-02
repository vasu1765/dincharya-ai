"""Explicit synthetic application configuration for the recovery migrations."""
import json
from uuid import uuid4

from dincharya.authority_journal import InvalidTransition
from dincharya.journal_operations import JournalOperations, _idle


class JournalGateway:
    """Bind authenticated Review callbacks without changing intent dispatch."""

    def __init__(self, journal, attestor, gateway):
        journal.require_authority_tip()
        _idle(gateway)
        if gateway.execute("SELECT beta.journal_synthetic_runtime()").fetchone() != (True,):
            raise InvalidTransition("Synthetic journal gateway is unavailable")
        self.gateway = gateway
        self.operations = JournalOperations(journal,attestor,gateway)

    def _binding(self, statement, arguments):
        try:
            row = self.gateway.execute(statement,arguments).fetchone()
        except Exception as exc:
            if getattr(exc,"sqlstate",None)!="P0002":
                raise
            return None
        return row[0] if row else None

    def _decision(self, event, statement, args):
        binding = self._binding(statement,args)
        if binding is None:
            return None
        return self.operations.execute(event,binding["object"],binding["evidence"],args,
                                       operation_id=str(uuid4()))

    def decide(self, actor, bot, proposal, origin, accept):
        args = actor,bot,proposal,origin,accept
        row = self._decision("approval_consumption",
                             "SELECT beta.journal_approval_binding(%s,%s,%s,%s,%s)",args)
        if row is not None:
            return row
        return self.gateway.execute("SELECT * FROM beta.journal_replay_decision(%s,%s,%s,%s,%s)",args).fetchone()

    def decide_preference(self, actor, bot, change, origin, accept):
        args = actor,bot,change,origin,accept
        row = self._decision("preference_change",
                             "SELECT beta.journal_preference_binding(%s,%s,%s,%s,%s)",args)
        if row is not None:
            return row[0]
        return self.gateway.execute("SELECT beta.journal_replay_preference(%s,%s,%s,%s)",args[:4]).fetchone()[0]


def configure_recorded_recovery(review, journal, attestor, delivery):
    """Explicit fixture opt-in using a recorded UI and synthetic worker."""
    from dincharya.daily_sdk import RecordedSDK
    from dincharya.journal_delivery import JournalDelivery
    from dincharya.personal_recorded import Recorder

    if type(review.record) not in (RecordedSDK,Recorder) or type(delivery) is not JournalDelivery \
            or delivery.journal is not journal:
        raise InvalidTransition("Recovery integration requires recorded UI and synthetic delivery")
    review.journal_application = JournalGateway(journal,attestor,review.conn)
    return delivery.run_once


class JournalLunarAdministration:
    """Reviewer and publisher use distinct operation-role sessions."""

    def __init__(self, journal, attestor, reviewer, publisher):
        if len({id(attestor),id(reviewer),id(publisher)})!=3:
            raise ValueError("Distinct journal, reviewer and publisher database identities required")
        self.reviews = JournalOperations(journal,attestor,reviewer)
        self.publications = JournalOperations(journal,attestor,publisher)

    def authorize(self, qualification, digest, version, expires_utc):
        q = json.loads(qualification)
        obj = dict(profile_sha256=q["profile_sha256"],qualification_sha256=digest,authorization_version=version)
        return self.reviews.execute("grant_authorization",obj,
                                    dict(candidate_sha256=q["candidate_sha256"],expires_at=expires_utc),
                                    (qualification,digest,version,expires_utc),operation_id=str(uuid4()))[0]

    def publish(self, artifact, profile_digest, qualification_digest, version):
        obj = dict(profile_sha256=profile_digest,qualification_sha256=qualification_digest,
                   authorization_version=version)
        self.publications.execute("profile_publication",obj,{},
                                  (artifact,profile_digest,qualification_digest,version),operation_id=str(uuid4()))

    def withdraw(self, profile_digest, reason_digest):
        return self.publications.execute("profile_withdrawal",dict(profile_sha256=profile_digest),
                                         dict(reason_sha256=reason_digest),(profile_digest,reason_digest),
                                         operation_id=str(uuid4()))[0]
