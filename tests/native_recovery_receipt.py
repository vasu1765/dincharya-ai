"""Networkless native acceptance for one send and an exact restored receipt."""
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

import psycopg
from psycopg import errors, sql

from dincharya.authority_journal import AuthorityJournal, InvalidTransition, canonical, record_bytes
from dincharya.journal_delivery import DeliveryEvidence, JournalDelivery, SyntheticTransportVerifier, evidence_digest
from dincharya.journal_delivery_pg import ReviewedPostgresReceipt, SyntheticPostgresDelivery

SOCKET = Path("/var/run/postgresql")
STATE = SOCKET/"recovery-receipt-fixture"
DB_HEAD = sha256(b"fixture has zero journal operation markers").hexdigest()
STAGE = "python_preflight"


def check(condition, reason):
    if not condition:
        raise AssertionError(reason)


def connect(stack, database, role=None):
    cn = stack.enter_context(psycopg.connect(host=str(SOCKET), dbname=database,
                                             user="postgres", autocommit=True, connect_timeout=5))
    if role:
        cn.execute(sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(role)))
    return cn


def persist(name, data):
    with (STATE/name).open("xb") as fd:
        fd.write(data)
        fd.flush()
        os.fsync(fd.fileno())


def send(archive):
    global STAGE
    STAGE = "claim_and_transport"
    STATE.mkdir(mode=0o700)
    key, transport_key = os.urandom(32), os.urandom(32)
    with ExitStack() as stack:
        db = "dincharya_personal_candidate"
        admin = connect(stack, db)
        epoch, = admin.execute("SELECT epoch FROM beta.authority").fetchone()
        check(admin.execute("SELECT count(*) FROM beta.journal_operation").fetchone() == (0,), "archive operation state")
        journal = stack.enter_context(AuthorityJournal.create(STATE/"journal", key, authority_epoch=str(epoch)))
        journal.checkpoint(str(uuid4()),DB_HEAD,archive)
        checkpoint = journal.head
        attestor = connect(stack, db, "personal_journal_attestor")
        gateway = connect(stack, db, "personal_gateway")
        worker = connect(stack, db, "personal_worker")
        for session in gateway, worker:
            check(session.execute("SELECT beta.acquire()").fetchone() == (True,), "ownership")
        verifier = SyntheticTransportVerifier(transport_key)

        def transport(claim, operation):
            # This fsynced exclusive file is the independent invocation counter.
            persist("invocation",operation.encode("ascii"))
            intent, latest = journal.operation(operation)
            check(latest["phase"] == "intent", "send must see durable intent")
            record = sha256(record_bytes(intent)).hexdigest()
            bound = admin.execute("SELECT lease,attempt,intent_sha256 FROM beta.journal_delivery_reservation WHERE operation=%s",
                                  (operation,)).fetchone()
            check((str(bound[0]),bound[1],bound[2]) == (claim.lease,claim.number,record), "exact reservation")
            check((STATE/"journal"/"journal.log").read_bytes().endswith(record_bytes(intent)), "durable bytes")
            payload = canonical(dict(chat=101,message=23001))
            receipt = DeliveryEvidence("sent",payload,verifier.tag(claim,operation,"sent",payload))
            persist("receipt", canonical(dict(outcome=receipt.outcome,tag=receipt.tag,payload=payload.hex())))
            return receipt

        driver = JournalDelivery(journal,SyntheticPostgresDelivery(attestor,worker),transport,verifier)
        check(driver.run_once() == "sent", "one signed send")
        STAGE = "verify_database_finalization"
        check(admin.execute("SELECT state,attempts,chat,message FROM beta.slot").fetchall() ==
              [("sent",1,101,23001)], "original receipt state")
        check(admin.execute("SELECT count(*) FROM beta.journal_delivery_outcome WHERE outcome='sent'").fetchone() == (1,),
              "one original journal-bound outcome")
        persist("pins", canonical(dict(key=key.hex(),transport_key=transport_key.hex(),tip=journal.head,
                                      checkpoint=checkpoint)))
    print("PASS native fake transport calls=1 original_sent=1 original_reservations=1")


def denied(action):
    try:
        action()
    except errors.InsufficientPrivilege:
        return
    raise AssertionError("expected restricted permit")


def recover(archive):
    global STAGE
    STAGE = "inspect_pre_send_restore"
    with ExitStack() as stack:
        db = "dincharya_recovery_fixture_receipt"
        admin = connect(stack,db)
        check(admin.execute("SELECT state,attempts FROM beta.slot").fetchall() == [("pending",0)],"pre-send restore state")
        check(admin.execute("SELECT count(*) FROM beta.journal_delivery_outcome").fetchone() == (0,), "no restored receipt")
        admin.execute("SELECT beta.fence_restore()")
        enabled, epoch = admin.execute("SELECT enabled,epoch FROM beta.authority").fetchone()
        check(not enabled,"restore must remain disabled")
        pins = json.loads((STATE/"pins").read_bytes())
        journal = stack.enter_context(AuthorityJournal.open(STATE/"journal",bytes.fromhex(pins["key"]),
                                                            trusted_head=pins["tip"]))
        journal.renew_epoch(str(epoch),archive,pins["checkpoint"]["record_digest"])
        receipt = json.loads((STATE/"receipt").read_bytes())
        evidence = DeliveryEvidence(receipt["outcome"],bytes.fromhex(receipt["payload"]),receipt["tag"])
        operation = (STATE/"invocation").read_text()
        attestor = connect(stack,db,"personal_journal_attestor")
        operator = connect(stack,db,"personal_operator")
        worker = connect(stack,db,"personal_worker")
        invocations = 1

        def forbidden(*args):
            nonlocal invocations
            invocations += 1
            raise AssertionError("transport must never run on restore")
        driver = JournalDelivery(journal,SyntheticPostgresDelivery(attestor,worker),forbidden,
                                 SyntheticTransportVerifier(bytes.fromhex(pins["transport_key"])))
        reviewer = ReviewedPostgresReceipt(journal,attestor,operator)
        STAGE = "exact_reviewed_permit"
        try:
            reviewer.attest(driver,operation,replace(evidence,payload=b"altered synthetic receipt"))
        except InvalidTransition:
            pass
        else:
            raise AssertionError("altered receipt accepted")
        binding = reviewer.attest(driver,operation,evidence)
        now = datetime.now(timezone.utc)
        denied(lambda:reviewer.review(str(uuid4()),operation,"0"*64,"1"*64,now+timedelta(minutes=5)))
        denied(lambda:reviewer.review(str(uuid4()),operation,binding,"1"*64,now-timedelta(seconds=1)))
        permit = str(uuid4())
        reviewer.review(permit,operation,binding,"2"*64,now+timedelta(minutes=5))
        claim,_ = driver.verified_sent(operation,evidence)
        statement = "SELECT beta.apply_recovery_receipt(%s,%s,%s,%s,%s,%s,%s,%s)"
        args = (permit,operation,str(epoch),*claim.identity,journal.head["record_digest"],evidence_digest(evidence))
        for idx,bad in ((0,str(uuid4())),(1,str(uuid4())),(2,str(uuid4())),(3,str(uuid4())),(5,1),
                        (6,"0"*64),(7,"0"*64)):
            trial = list(args)
            trial[idx]=bad
            denied(lambda:operator.execute(statement,trial))
        STAGE = "consume_and_verify_recovered_receipt"
        check(reviewer.consume(permit,driver,operation,evidence), "settle exact authorized receipt")
        denied(lambda:reviewer.consume(permit,driver,operation,evidence))
        check(admin.execute("SELECT state,chat,message FROM beta.slot").fetchall() ==
              [("sent",101,23001)],"one restored final receipt")
        check(admin.execute("SELECT count(*) FROM beta.recovered_delivery_resolution").fetchone() == (1,),
              "one immutable permit consumption")
        check(invocations == 1 and (STATE/"invocation").read_text()==operation, "exactly one invocation")
        print("PASS restored_pending=1 reconciled_sent=1 permit_consumed=1 transport_calls_total=1")


if __name__ == "__main__":
    try:
        check(version("psycopg")=="3.2.13","reviewed psycopg pin")
        phase, archive = sys.argv[1:]
        {"send":send,"recover":recover}[phase](archive)
    except Exception as exc:
        print(f"FAIL python_stage={STAGE} exception={type(exc).__name__} SQLSTATE={getattr(exc,'sqlstate',None)}")
        raise SystemExit(1)
