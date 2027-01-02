"""Explicit journal-bound application configuration for the recovery schema."""
from dataclasses import dataclass
from datetime import datetime
import json
from uuid import uuid4

import httpx

from dincharya.attended_gateway import identity, positive, private
from dincharya.authority_journal import AuthorityJournal, InvalidTransition, canonical
from dincharya.journal_delivery import DeliveryEvidence, JournalDelivery, NotSent
from dincharya.journal_delivery_pg import PostgresJournalDelivery
from dincharya.journal_operations import JournalOperations, _idle


class NotConfirmed(Exception):
    """Telegram was asked to send and did not confirm it."""


class JournalGateway:
    """Bind authenticated Review callbacks without changing intent dispatch."""

    def __init__(self, journal, attestor, gateway, *, runtime=False):
        journal.require_authority_tip()
        _idle(gateway)
        if runtime:
            _runtime_identity(gateway, "personal_gateway", journal.head["authority_epoch"])
        elif gateway.execute("SELECT beta.journal_synthetic_runtime()").fetchone() != (True,):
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


def _runtime_identity(connection, role, epoch):
    _idle(connection)
    row = connection.execute("SELECT current_database(),session_user,current_user,beta.journal_runtime_epoch(),"
                             "pg_postmaster_start_time(),inet_server_addr(),inet_server_port()").fetchone()
    if (row is None or row[:3] != ("dincharya_personal_candidate",role,role) or str(row[3]) != epoch):
        raise InvalidTransition("Journal runtime role or enabled epoch mismatch")
    connection.execute("SET synchronous_commit=on")
    return row[4:]


@dataclass(frozen=True, slots=True)
class RuntimeCustody:
    """Constructed by the reviewed owner launcher with already-open local custody ports."""

    journal: AuthorityJournal
    tip: object
    attestor: object
    operator: object
    receipts: object
    approval_sha256: str | None = None

    def bind(self, gateway, worker):
        if (not isinstance(self.journal,AuthorityJournal)
                or len({id(gateway),id(worker),id(self.attestor),id(self.operator)}) != 4
                or any(connection is None for connection in (self.attestor,self.operator))
                or not callable(getattr(self.receipts,"record",None))
                or not callable(getattr(self.receipts,"authenticate",None))):
            raise InvalidTransition("Complete and separate journal runtime custody is required")
        epoch = self.journal.head["authority_epoch"]
        server = {_runtime_identity(connection, role, epoch) for role,connection in (
            ("personal_gateway",gateway),("personal_worker",worker),
            ("personal_journal_attestor",self.attestor),("personal_operator",self.operator))}
        if len(server) != 1:
            raise InvalidTransition("Runtime sessions do not share the same PostgreSQL instance")
        self.journal.bind_tip_custodian(self.tip)
        return JournalGateway(self.journal,self.attestor,gateway,runtime=True)

    def worker(self, connection, record, owner, bot, learning=False, buttons=False, hold=False):
        from dincharya.daily_notice import BACKUP, BUTTONS, reminder_text

        store = PostgresJournalDelivery(self.attestor,connection)

        def prepare(claim):
            body = store.body(claim)
            if body is None or body[0] != owner:
                raise InvalidTransition("Journaled reminder destination or lease mismatch")
            starts = datetime.fromisoformat(claim.occurrence_start)
            text = reminder_text(body[1],starts)
            message = {"chat_id":owner}
            study = store.study(claim) if learning else None
            if study is not None:       # a study session: name its topic and offer a report
                session,topic = study
                text += f"\nTopic: {topic}"
                message["reply_markup"] = {"inline_keyboard":[[{"text":label,"callback_data":f"ad/{action}/{session}"}
                    for label,action in (("Done","done"),("Partly","partial"),("Skip","skipped"))]]}
            elif buttons:               # an ordinary reminder: Later and Done
                message["reply_markup"] = BUTTONS
            if buttons and store.backup(claim):
                text += f"\n{BACKUP}"
            return {**message,"text":text}

        def transport(claim, operation):
            try:
                message = prepare(claim)
            except Exception as error:
                raise NotSent("Reminder could not be prepared") from error
            try:
                reply = record("sendMessage", message)
                result = reply["result"]
                if not (reply["ok"] is True and identity(result.get("from"),bot,True)
                        and private(result.get("chat"),owner) and positive(result.get("message_id"))
                        and result.get("text") == message["text"]):
                    raise ValueError("Journaled reminder receipt mismatch")
            except (httpx.ConnectError,httpx.ConnectTimeout) as error:
                raise NotSent("No connection to Telegram") from error
            except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError) as error:
                raise NotConfirmed("Telegram did not confirm the reminder") from error
            payload = canonical({"chat":owner,"message":result["message_id"]})
            receipt = self.receipts.record(claim,operation,payload)
            if not isinstance(receipt,DeliveryEvidence) or receipt.outcome != "sent" or receipt.payload != payload:
                raise InvalidTransition("Receipt custody did not preserve the exact send result")
            return receipt

        delivery = JournalDelivery(self.journal,store,transport,self.receipts,retry_unsent=hold)

        def run():
            outcome, failure = delivery.run_once(), delivery.failure
            if not hold:
                if outcome == "uncertain":
                    raise InvalidTransition("Journaled delivery requires inspection")
                return
            # Only what Telegram did, or no connection to it, is passed over. A database, journal or receipt error ends the runtime.
            if outcome is None or failure is None or isinstance(failure,NotConfirmed):
                return
            if not isinstance(failure,NotSent):
                raise failure
            if failure.__cause__ is not None and not isinstance(failure.__cause__,httpx.HTTPError):
                raise failure.__cause__

        return run


def bind_runtime(gateway, worker, custody):
    """Detect the recovery schema and fail closed before transport setup."""
    _idle(gateway)
    row = gateway.execute("SELECT to_regprocedure('beta.journal_operation_outcome(uuid,uuid,text)') IS NOT NULL").fetchone()
    if row == (False,) and custody is None:
        return None
    if row != (True,) or not isinstance(custody,RuntimeCustody):
        raise InvalidTransition("Recovery schema requires explicitly provisioned runtime custody")
    return custody.bind(gateway,worker)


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
