"""Networkless native acceptance for one send and an exact restored receipt."""
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
import signal
import subprocess
from pathlib import Path
import sys
from uuid import uuid4

import psycopg
from psycopg import errors, sql

from dincharya.authority_journal import AuthorityJournal, InvalidTransition, canonical, record_bytes
from dincharya.journal_delivery import DeliveryEvidence, JournalDelivery, SyntheticTransportVerifier, evidence_digest
from dincharya.journal_delivery_pg import ReviewedPostgresReceipt, SyntheticPostgresDelivery
from dincharya.recovery_activation import activate, owner_tag, plan_review, stage_activation

SOCKET = Path("/var/run/postgresql")
STATE = SOCKET/"recovery-receipt-fixture"
DB_HEAD = sha256(b"fixture has zero journal operation markers").hexdigest()
STAGE = "python_preflight"


class FixtureMismatch(Exception):
    pass


def check(condition, reason):
    if not condition:
        raise FixtureMismatch(reason)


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
        # This post-checkpoint approval origin is absent from the older dump.
        prior = journal.begin("approval_consumption",dict(proposal_id=str(uuid4()),revision=1,decision="accept"),
                              dict(request_id=23002,receipt_sha256="4"*64))
        journal.finish(prior["operation_id"],"commit")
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
        admin.execute("""INSERT INTO beta.slot(occurrence,minutes,due,state,attempts,lease,deadline)
                         SELECT id,5,now(),'sending',1,gen_random_uuid(),now()+interval '1 minute' FROM beta.occurrence""")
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
        check(admin.execute("SELECT state,chat,message FROM beta.slot ORDER BY minutes").fetchall() ==
              [("sent",101,23001),("uncertain",None,None)],"one restored final receipt")
        check(admin.execute("SELECT count(*) FROM beta.recovered_delivery_resolution").fetchone() == (1,),
              "one immutable permit consumption")
        check(invocations == 1 and (STATE/"invocation").read_text()==operation, "exactly one invocation")
        print("PASS restored_pending=1 reconciled_sent=1 permit_consumed=1 transport_calls_total=1")

        # Keep the independently observed post-renewal tip separate from the
        # restored database. Load the review before opening a new writer.
        tip = journal.head
        journal.close()
        review = plan_review(STATE/"journal",bytes.fromhex(pins["key"]),checkpoint_head=pins["checkpoint"],
                             archive_sha256=archive,database_head_sha256=DB_HEAD,trusted_tip=tip)
        activation_fixture(stack, db, admin, attestor, operator, review, tip, pins)


def activation_fixture(stack, db, admin, attestor, operator, review, tip, pins):
    global STAGE
    STAGE = "reviewed_activation"
    journal = stack.enter_context(AuthorityJournal.open(STATE/"journal",bytes.fromhex(pins["key"]),
                                                        trusted_head=tip))
    key = os.urandom(32)
    expiry = datetime.now(timezone.utc)+timedelta(minutes=5)
    omitted = dict(review,plan=dict(review["plan"],sent_operations=[]))
    try:
        stage_activation(journal,attestor,omitted,expiry,owner_tag(key,omitted,expiry),key)
    except InvalidTransition:
        pass
    else:
        raise AssertionError("signed but incomplete history passed")
    stale = dict(review,generation=review["generation"]-1)
    try:
        stage_activation(journal,attestor,stale,expiry,owner_tag(key,stale,expiry),key)
    except InvalidTransition:
        pass
    else:
        raise AssertionError("stale generation passed")
    tag = owner_tag(key,review,expiry)
    # No synthetic activation permission is seeded by the migration.
    denied(lambda:activate(operator,(review["epoch"],review["generation"],"1"*64,"2"*64)))
    admin.execute("GRANT personal_recovery_activation_test TO personal_journal_attestor,personal_operator")
    token = stage_activation(journal,attestor,review,expiry,tag,key)
    check(stage_activation(journal,attestor,review,expiry,tag,key)==token, "exact attestation replay")
    denied(lambda:activate(operator,(*token[:3],"0"*64)))
    check(admin.execute("SELECT enabled FROM beta.authority").fetchone()==(False,), "review cannot activate")
    for phase,expected in (("before-commit",False),("after-commit",True)):
        STAGE = "activation_interruption_"+phase
        result = subprocess.run([sys.executable,"-B",__file__,phase,str(token[0]),str(token[1]),*token[2:]],
                                capture_output=True,timeout=15)
        check(result.returncode==-signal.SIGKILL,"activation process did not reach injected kill")
        check(admin.execute("SELECT enabled FROM beta.authority").fetchone()==(expected,), "activation commit boundary")
        check(admin.execute("SELECT count(*) FROM beta.recovery_activation_commit").fetchone()==(int(expected),),
              "exactly one activation marker")
    denied(lambda:activate(operator,token))
    check(admin.execute("SELECT count(*) FROM beta.recovery_burned_request WHERE request_id=23002").fetchone()==(1,),
          "burned request absent for post-checkpoint approval")
    check(admin.execute("SELECT count(*) FROM beta.occurrence WHERE enabled AND starts>clock_timestamp()").fetchone()==(0,),
          "restored future occurrences remain disabled")
    check(admin.execute("SELECT state FROM beta.slot ORDER BY minutes").fetchall()==[("sent",),("uncertain",)],
          "terminal receipt and quarantine preserved")
    admin.execute("UPDATE beta.authority SET enabled=false")
    denied(lambda:admin.execute("UPDATE beta.authority SET enabled=true"))
    print("PASS activation SIGKILLs=2 committed=1 replay_denied=1 burned_requests=1 restored_active=0 uncertain=1")


def kill_activation(phase, token):
    with ExitStack() as stack:
        operator = connect(stack,"dincharya_recovery_fixture_receipt","personal_operator")
        with operator.transaction():
            result = operator.execute("SELECT beta.activate_recovered_epoch(%s,%s,%s,%s)",token).fetchone()
            check(result==(True,), "activation")
            if phase=="before-commit":
                os.kill(os.getpid(),signal.SIGKILL)
        os.kill(os.getpid(),signal.SIGKILL)


if __name__ == "__main__":
    try:
        check(version("psycopg")=="3.2.13","reviewed psycopg pin")
        phase = sys.argv[1]
        if phase in ("before-commit","after-commit"):
            epoch, gen, sha, owner = sys.argv[2:]
            kill_activation(phase,(epoch,int(gen),sha,owner))
        else:
            {"send":send,"recover":recover}[phase](sys.argv[2])
    except FixtureMismatch as exc:
        print(f"FAIL python_stage={STAGE} assertion={exc}")
        raise SystemExit(1)
    except Exception as exc:
        print(f"FAIL python_stage={STAGE} exception={type(exc).__name__} SQLSTATE={getattr(exc,'sqlstate',None)}")
        raise SystemExit(1)
