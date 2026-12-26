"""Networkless native acceptance for one send and an exact restored receipt."""
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
from importlib.metadata import version
import json
import os
import signal
import subprocess
from pathlib import Path
import sys
import traceback
from uuid import uuid4
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import psycopg
from psycopg import errors, sql

from dincharya.authority_journal import AuthorityJournal, InvalidTransition, _atomic_write, _read_json, canonical, record_bytes
from dincharya.journal_delivery import DeliveryEvidence, JournalDelivery, SyntheticTransportVerifier, evidence_digest
from dincharya.journal_delivery_pg import ReviewedPostgresReceipt, SyntheticPostgresDelivery
from dincharya.recovery_activation import activate, owner_tag, plan_review, stage_activation
from dincharya.recovery_inspection import inspect_recovery, reconcile_withdrawals
from dincharya.daily_live import LiveReview
from dincharya.journal_runtime import JournalLunarAdministration, RuntimeCustody, bind_runtime, configure_recorded_recovery
from dincharya.personal_recorded import Recorder, dispatch_recorded
from dincharya.segmented_journal import migrate_offline
from lunar_qualification_fixture import prepare
from lunar_profile_fixture import SOURCE, artifact
from dincharya.lunar_persistence import canonical as lunar_canonical, digest as lunar_digest

SOCKET = Path("/var/run/postgresql")
FRESH = os.environ.get("RECOVERY_FRESH_CLUSTER") == "1"
STATE = (Path("/fixture-custody") if FRESH else SOCKET)/"recovery-receipt-fixture"
ROLES = ("personal_gateway","personal_worker","personal_journal_attestor","personal_operator",
         "personal_lunar_reviewer","personal_lunar_publisher")
DB_HEAD = sha256(b"fixture has zero journal operation markers").hexdigest()
STAGE = "python_preflight"


class FixtureMismatch(Exception):
    pass


def check(condition, reason):
    if not condition:
        raise FixtureMismatch(reason)


def connect(stack, database, role=None):
    options = dict(host=str(SOCKET),dbname=database,user=role if FRESH and role else "postgres",
                   autocommit=True,connect_timeout=5)
    if FRESH:
        options["password"] = role_proof(role) if role else os.environ["RECOVERY_FIXTURE_ADMIN"]
    cn = stack.enter_context(psycopg.connect(**options))
    if role and not FRESH:
        cn.execute(sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(role)))
    return cn


def role_proof(role):
    seed = bytes.fromhex(os.environ["RECOVERY_FIXTURE_ROLE_SEED"])
    return hmac.new(seed,role.encode("ascii"),sha256).hexdigest()


def provision(database):
    global STAGE
    STAGE = "fresh_login_roles"
    check(FRESH and database in ("dincharya_personal_candidate","dincharya_recovery_fixture_receipt"),"isolated mode")
    with ExitStack() as stack:
        admin = connect(stack,database)
        rows = admin.execute("SELECT rolname,rolcanlogin,rolsuper,rolcreaterole,rolcreatedb FROM pg_roles "
                             "WHERE rolname=ANY(%s)",(list(ROLES),)).fetchall()
        check(set(rows)=={(role,False,False,False,False) for role in ROLES},"fresh unprivileged roles")
        check(admin.execute("SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member "
                            "WHERE r.rolname=ANY(%s)",(list(ROLES),)).fetchone()==(0,),"no carried memberships")
        admin.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database)))
        for role in ROLES:
            admin.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(role_proof(role))))
            admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database),sql.Identifier(role)))
        for role in ROLES:
            cn = connect(stack,database,role)
            check(cn.execute("SELECT session_user,current_user").fetchone()==(role,role),"separate authenticated login")
        for i, role in enumerate(ROLES):
            cn = connect(stack,database,role)
            denied(lambda:cn.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(ROLES[(i+1)%len(ROLES)]))))
    print("PASS provisioned_direct_logins=6 cross_role_denied=6 carried_memberships=0")


def persist(name, data):
    with (STATE/name).open("xb") as fd:
        fd.write(data)
        fd.flush()
        os.fsync(fd.fileno())


class FixtureTip:
    def __init__(self, head):
        self.head = head

    def read(self):
        return self.head.copy()

    def advance(self, expected, updated):
        if self.head != expected:
            return False
        self.head = updated.copy()
        return True


class DurableFixtureTip:
    def __init__(self):
        self.folder = STATE/"independent-tip"

    def initialize(self,head):
        self.folder.mkdir(mode=0o700)
        _atomic_write(self.folder,"head.json",canonical(head))

    def read(self):
        return _read_json(self.folder,"head.json")

    def advance(self,expected,updated):
        if self.read() != expected:
            return False
        _atomic_write(self.folder,"head.json",canonical(updated))
        return True


def seed_archived_grant(_):
    """Create an unpublished, current-epoch grant before pg_dump."""
    global STAGE
    STAGE = "seed_journal_bound_archived_grant"
    check(FRESH, "isolated mode")
    STATE.mkdir(mode=0o700)
    key = os.urandom(32)
    with ExitStack() as stack:
        database = "dincharya_personal_candidate"
        admin = connect(stack, database)
        epoch, = admin.execute("SELECT epoch FROM beta.authority").fetchone()
        journal = stack.enter_context(AuthorityJournal.create(STATE/"legacy-journal",key,authority_epoch=str(epoch)))
        witness = DurableFixtureTip()
        witness.initialize(journal.head)
        journal.bind_tip_custodian(witness)
        attestor = connect(stack,database,"personal_journal_attestor")
        reviewer = connect(stack,database,"personal_lunar_reviewer")
        publisher = connect(stack,database,"personal_lunar_publisher")
        now = datetime.now(timezone.utc)
        raw, qualification = prepare(now.astimezone(ZoneInfo("Asia/Kolkata")).date(),12)
        profile, receipt = sha256(raw).hexdigest(), sha256(qualification).hexdigest()
        expiry = (now+timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lunar = JournalLunarAdministration(journal,attestor,reviewer,publisher)
        check(lunar.authorize(qualification.decode(),receipt,1,expiry)==1, "archived grant created through reviewer")
        head = archived_database_head(admin)
        _atomic_write(STATE,"archived-grant",canonical(dict(key=key.hex(),tip=journal.head,epoch=str(epoch),
            database_head=head,profile=profile,receipt=receipt,artifact=raw.decode("ascii"))))
    print("PASS archived_old_epoch_unexpired_grants=1 published_profiles=0 bound_markers=1")


def archived_database_head(admin):
    rows = admin.execute("""SELECT i.operation::text,i.event,i.epoch::text,i.intent_sha256,m.outcome
        FROM beta.journal_intent i JOIN beta.journal_operation m USING(operation) ORDER BY i.operation""").fetchall()
    check(len(rows)==1 and rows[0][1]=="grant_authorization" and rows[0][-1]=="1",
          "one durable archived grant marker")
    return sha256(canonical(rows)).hexdigest()


def send(archive):
    global STAGE
    STAGE = "claim_and_transport"
    seed = _read_json(STATE,"archived-grant") if FRESH else None
    if not FRESH:
        STATE.mkdir(mode=0o700)
    key = bytes.fromhex(seed["key"]) if seed else os.urandom(32)
    transport_key = os.urandom(32)
    with ExitStack() as stack:
        db = "dincharya_personal_candidate"
        admin = connect(stack, db)
        epoch, = admin.execute("SELECT epoch FROM beta.authority").fetchone()
        path = STATE/("legacy-journal" if FRESH else "journal")
        if seed:
            check(archived_database_head(admin)==seed["database_head"] and str(epoch)==seed["epoch"],
                  "archive is bound to exact pre-send operation head")
            witness = DurableFixtureTip()
            check(witness.read()==seed["tip"], "pre-archive independent grant tip")
            journal = stack.enter_context(AuthorityJournal.open(path,key,trusted_head=witness.read()))
            journal.bind_tip_custodian(witness)
            database_head = seed["database_head"]
        else:
            check(admin.execute("SELECT count(*) FROM beta.journal_operation").fetchone()==(0,), "archive operation state")
            journal = stack.enter_context(AuthorityJournal.create(path,key,authority_epoch=str(epoch)))
            database_head = DB_HEAD
        journal.checkpoint(str(uuid4()),database_head,archive)
        checkpoint = journal.head
        # This post-checkpoint approval origin is absent from the older dump.
        prior = journal.begin("approval_consumption",dict(proposal_id=str(uuid4()),revision=1,decision="accept"),
                              dict(request_id=23002,receipt_sha256="4"*64))
        journal.finish(prior["operation_id"],"commit")
        attestor = connect(stack, db, "personal_journal_attestor")
        operator = connect(stack, db, "personal_operator")
        gateway = connect(stack, db, "personal_gateway")
        worker = connect(stack, db, "personal_worker")
        if FRESH:
            publisher = connect(stack,db,"personal_lunar_publisher")
            today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
            synthetic = lunar_canonical(artifact(today)).encode("ascii")
            denied(lambda:publisher.execute("SELECT beta.admit_synthetic_lunar(%s,%s,%s)",
                        (synthetic.decode("ascii"),lunar_digest(synthetic),lunar_digest(SOURCE))))
            check(admin.execute("SELECT count(*) FROM beta.lunar_profile").fetchone()==(0,),"no synthetic authority")
            print("PASS production_like_synthetic_admission_denied=1 profiles_written=0")
        for session in gateway, worker:
            check(session.execute("SELECT beta.acquire()").fetchone() == (True,), "ownership")
        verifier = SyntheticTransportVerifier(transport_key)

        class Receipts(SyntheticTransportVerifier):
            def record(self, claim, operation, payload):
                receipt = DeliveryEvidence("sent",payload,self.tag(claim,operation,"sent",payload))
                persist("receipt", canonical(dict(outcome=receipt.outcome,tag=receipt.tag,payload=payload.hex())))
                return receipt

        if FRESH:
            tip = journal.head
            journal.close()
            check(witness.read()==tip,"pre-migration independent journal tip")
            check(migrate_offline(path,STATE/"journal",key,trusted_head=witness.read())==tip,"exact offline journal migration")
            journal = stack.enter_context(AuthorityJournal.open(STATE/"journal",key,trusted_head=witness.read()))
        else:
            witness = FixtureTip(journal.head)
        if FRESH:
            journal.bind_tip_custodian(witness)
        custody = RuntimeCustody(journal,witness,attestor,operator,Receipts(transport_key))
        try:
            bind_runtime(gateway,worker,None)
        except InvalidTransition:
            pass
        else:
            raise AssertionError("Unconfigured recovery startup did not fence")
        gate_sql = "SELECT beta.journal_live_gate(101::bigint,102::bigint,%s,'daily',%s,%s)"
        admin.execute("""INSERT INTO beta.live_release(epoch,digest,profile,opens,closes)
                       VALUES (%s,%s,'daily',now()-interval '1 minute',now()+interval '10 minutes')""",
                      (epoch,"0"*64))
        denied(lambda:gateway.execute(gate_sql,("0"*64,"start",None)))
        admin.execute("GRANT personal_journal_runtime TO personal_gateway,personal_worker,"
                      "personal_journal_attestor,personal_operator")
        denied(lambda:gateway.execute("SELECT beta.live_gate(101::bigint,102::bigint,%s,'daily','start',NULL)",
                                      ("0"*64,)))
        application = bind_runtime(gateway,worker,custody)
        check(gateway.execute(gate_sql,("0"*64,"start",None)).fetchone()==(0,),"recovery runtime starts in exact gate")
        check(gateway.execute(gate_sql,("0"*64,"check",None)).fetchone()==(0,),"authorized polling cursor")
        print("PASS explicit runtime gate starts=1 legacy_start_denied=1 unscoped_start_denied=1")
        reminder = Recorder(101,102,allocate=lambda:23001)

        def transport(method, body):
            operation, lease, attempt, intent_digest = admin.execute(
                "SELECT operation,lease,attempt,intent_sha256 FROM beta.journal_delivery_reservation").fetchone()
            operation = str(operation)
            # This fsynced exclusive file is the independent invocation counter.
            persist("invocation",operation.encode("ascii"))
            intent, latest = journal.operation(operation)
            check(latest["phase"] == "intent", "send must see durable intent")
            record = sha256(record_bytes(intent)).hexdigest()
            check((str(lease),attempt,intent_digest) ==
                  (intent["object"]["attempt_lease"],intent["object"]["attempt_number"],record), "exact reservation")
            files = sorted((STATE/"journal").glob("segment-*.log")) if FRESH else [STATE/"journal"/"journal.log"]
            check(files[-1].read_bytes().endswith(record_bytes(intent)), "durable bytes")
            check(witness.read()["record_digest"] == record, "independent send-intent pin")
            return reminder(method,body)

        recorder = Recorder(101,102)
        review = LiveReview(gateway,"synthetic fixture signer for tests only",SimpleNamespace(owner=101,bot=102,profile="daily"),
                            recorder,lambda *_: None)
        review.journal_application = application
        custody.worker(worker,transport,101,102)()
        check(list(reminder.calls) == ["sendMessage"], "one recorded send")
        STAGE = "verify_database_finalization"
        check(admin.execute("SELECT state,attempts,chat,message FROM beta.slot ORDER BY due").fetchall() ==
              [("sent",1,101,23001),("pending",0,None,None)], "original receipt and future state")
        check(admin.execute("SELECT count(*) FROM beta.journal_delivery_outcome WHERE outcome='sent'").fetchone() == (1,),
              "one original journal-bound outcome")
        exercise_application(stack,db,admin,attestor,gateway,journal,review,recorder)
        check(witness.read()==journal.head,"independent completed journal pin")
        persist("pins", canonical(dict(key=key.hex(),transport_key=transport_key.hex(),tip=journal.head,
                                      checkpoint=checkpoint,database_head=database_head)))
    print("PASS native fake transport calls=1 original_sent=1 original_reservations=1")


def exercise_application(stack, db, admin, attestor, gateway, journal, review, recorder):
    global STAGE
    STAGE = "journal_aware_application_callbacks"
    now = datetime.now(timezone.utc)
    cases = ((23003,"Schedule Class tomorrow from 06:00 to 07:15; 15 minutes before"),
             (23004,"/settings set default_duration 45"))

    def message(request,text):
        return dispatch_recorded(review,dict(update_id=request,message={
            "text":text,"date":int(now.timestamp()),"from":{"id":101,"is_bot":False},
            "chat":{"id":101,"type":"private"}}),now)

    def proposed(request,text):
        check(message(request,text)=="preview","deterministic preview")
        recorded = recorder.messages[max(recorder.messages)]
        return dict(id=f"fixture-{request}",message=recorded,**{"from":{"id":101,"is_bot":False}},
                    data=recorded["reply_markup"]["inline_keyboard"][0][0]["callback_data"])

    for request,text in cases:
        cb = proposed(request,text)
        before = journal.head["sequence"]
        if request==23003:
            legacy = LiveReview(gateway,"synthetic fixture signer for tests only",
                SimpleNamespace(owner=101,bot=102,profile="daily"),recorder,lambda *_: None)
            denied(lambda:legacy.callback_update(23100,cb,now))
        review.callback_update(request+100,cb,now)
        check(journal.head["sequence"]==before+2,"callback intent and commit")
        review.callback_update(request+200,cb,now)
        check(journal.head["sequence"]==before+2,"replay must not append another decision")
    check(admin.execute("SELECT duration_minutes,offsets,state FROM beta.proposal WHERE request_id=23003").fetchone()
          == (75,[15],"active"), "duration and offset through real gateway")
    check(admin.execute("SELECT settings->>'default_duration' FROM beta.preference_revision").fetchall()==[("45",)],
          "preference binding")

    STAGE = "journal_aware_synthetic_lunar"
    reviewer = connect(stack,db,"personal_lunar_reviewer")
    publisher = connect(stack,db,"personal_lunar_publisher")
    lunar = JournalLunarAdministration(journal,attestor,reviewer,publisher)
    profiles = []
    for ordinal in 11,26:
        raw, qualification = prepare(now.astimezone(ZoneInfo("Asia/Kolkata")).date(),ordinal)
        pd, qd = sha256(raw).hexdigest(), sha256(qualification).hexdigest()
        expiry = (now+timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        check(lunar.authorize(qualification.decode(),qd,1,expiry)==1, "invented grant")
        lunar.publish(raw.decode(),pd,qd,1)
        profiles.append(pd)
    message(23006,"Schedule yoga every Ekadashi at 6 AM for one hour; ordinary; Purnimanta")
    cb = proposed(23005,"first")
    review.callback_update(23105,cb,now)
    check(admin.execute("""SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
                          WHERE p.request_id=23005 AND p.duration_minutes=60 AND o.enabled""").fetchone()==(2,),
          "both qualified lunar members approved once")
    check(lunar.withdraw(profiles[0],"9"*64), "withdrawal through journal")
    check(admin.execute("SELECT count(*) FROM beta.lunar_profile_withdrawal").fetchone()==(1,), "negative authority")
    print("PASS journal gateway duration=75 offset=15 preference_revision=1 lunar_occurrences=2 legacy_denials=1")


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
        if FRESH:
            check(dict(admin.execute("SELECT state,count(*) FROM beta.slot GROUP BY state").fetchall()) ==
                  {"cancelled":2,"uncertain":1},"restore fenced before scoped connections")
            for role in ("personal_gateway","personal_worker"):
                cn = connect(stack,db,role)
                check(cn.execute("SELECT beta.acquire()").fetchone()==(False,),"disabled epoch excludes startup")
        else:
            check(admin.execute("SELECT state,attempts FROM beta.slot ORDER BY due").fetchall() ==
                  [("pending",0),("pending",0)],"pre-send restore state")
            check(admin.execute("SELECT count(*) FROM beta.occurrence WHERE enabled AND starts>now()").fetchone()==(1,),
                  "one restored future occurrence before fence")
            admin.execute("""INSERT INTO beta.slot(occurrence,minutes,due,state,attempts,lease,deadline)
                             SELECT id,5,now(),'sending',1,gen_random_uuid(),now()+interval '1 minute'
                             FROM beta.occurrence WHERE rule='11111111-1111-4111-8111-111111111111'""")
            admin.execute("SELECT beta.fence_restore()")
        check(admin.execute("SELECT count(*) FROM beta.journal_delivery_outcome").fetchone() == (0,), "no restored receipt")
        enabled, epoch = admin.execute("SELECT enabled,epoch FROM beta.authority").fetchone()
        check(not enabled,"restore must remain disabled")
        pins = json.loads((STATE/"pins").read_bytes())
        key = bytes.fromhex(pins["key"])
        if FRESH:
            check(archived_database_head(admin)==pins["database_head"], "restored pre-send operation head matches checkpoint")
            absent = inspect_recovery(None,key,checkpoint_head=pins["checkpoint"],archive_sha256=archive,
                                      database_head_sha256=pins["database_head"],trusted_tip=pins["tip"])
            stale = inspect_recovery(STATE/"journal",key,checkpoint_head=pins["checkpoint"],archive_sha256=archive,
                                     database_head_sha256=pins["database_head"],trusted_tip=pins["checkpoint"])
            check(absent.blockers==("missing_history",) and stale.blockers==("trusted_head_mismatch",),
                  "missing and stale independent history fenced")
            check(DurableFixtureTip().read()==pins["tip"],"independent source tip after fresh restore")
            print("PASS missing_history_denied=1 stale_independent_tip_denied=1")
        journal = stack.enter_context(AuthorityJournal.open(STATE/"journal",key,
                                                            trusted_head=pins["tip"]))
        if FRESH:
            journal.bind_tip_custodian(DurableFixtureTip())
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
        expires_soon = str(uuid4())
        reviewer.review(expires_soon,operation,binding,"3"*64,datetime.now(timezone.utc)+timedelta(seconds=1))
        admin.execute("SELECT pg_sleep(1.05)")
        denied(lambda:reviewer.consume(expires_soon,driver,operation,evidence))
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
        check(admin.execute("""SELECT s.state,s.chat,s.message FROM beta.slot s
              JOIN beta.occurrence o ON o.id=s.occurrence ORDER BY o.starts,s.minutes""").fetchall() ==
              [("sent",101,23001),("uncertain",None,None),("cancelled",None,None)],"one restored final receipt")
        check(admin.execute("SELECT count(*) FROM beta.recovered_delivery_resolution").fetchone() == (1,),
              "one immutable permit consumption")
        check(invocations == 1 and (STATE/"invocation").read_text()==operation, "exactly one invocation")
        print("PASS restored_pending=2 reconciled_sent=1 permit_consumed=1 expired_permit_denied=1 transport_calls_total=1")

        # Keep the independently observed post-renewal tip separate from the
        # restored database. Load the review before opening a new writer.
        tip = journal.head
        journal.close()
        review = plan_review(STATE/"journal",bytes.fromhex(pins["key"]),checkpoint_head=pins["checkpoint"],
                             archive_sha256=archive,database_head_sha256=pins["database_head"],trusted_tip=tip)
        check(reconcile_withdrawals(attestor,STATE/"journal",bytes.fromhex(pins["key"]),
              checkpoint_head=pins["checkpoint"],archive_sha256=archive,database_head_sha256=pins["database_head"],
              trusted_tip=tip)==1, "post-checkpoint withdrawal completed")
        activation_fixture(stack, db, admin, attestor, operator, review, tip, pins)


def activation_fixture(stack, db, admin, attestor, operator, review, tip, pins):
    global STAGE
    STAGE = "reviewed_activation"
    journal = stack.enter_context(AuthorityJournal.open(STATE/"journal",bytes.fromhex(pins["key"]),
                                                        trusted_head=tip))
    if FRESH:
        journal.bind_tip_custodian(DurableFixtureTip())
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
    denied(lambda:operator.execute("SELECT beta.activate_recovered_epoch(%s,%s,%s,%s)",
                                   (review["epoch"],review["generation"],"1"*64,"2"*64)))
    admin.execute("GRANT personal_recovery_activation_test TO personal_journal_attestor,personal_operator")
    token = stage_activation(journal,attestor,review,expiry,tag,key)
    check(stage_activation(journal,attestor,review,expiry,tag,key)==token, "exact attestation replay")
    denied(lambda:activate(journal,operator,(*token[:3],"0"*64)))
    check(admin.execute("SELECT enabled FROM beta.authority").fetchone()==(False,), "review cannot activate")
    for phase,expected in (("before-commit",False),("after-commit",True)):
        STAGE = "activation_interruption_"+phase
        result = subprocess.run([sys.executable,"-B",__file__,phase,str(token[0]),str(token[1]),*token[2:]],
                                capture_output=True,timeout=15)
        check(result.returncode==-signal.SIGKILL,"activation process did not reach injected kill")
        check(admin.execute("SELECT enabled FROM beta.authority").fetchone()==(expected,), "activation commit boundary")
        check(admin.execute("SELECT count(*) FROM beta.recovery_activation_commit").fetchone()==(int(expected),),
              "exactly one activation marker")
        check(admin.execute("SELECT count(*) FROM beta.recovery_enable_in_progress").fetchone()==(0,),
              "no transient permit retained after commit or interruption")
    denied(lambda:activate(journal,operator,token))
    check(admin.execute("SELECT count(*) FROM beta.recovery_burned_request WHERE request_id=23002").fetchone()==(1,),
          "burned request absent for post-checkpoint approval")
    check(admin.execute("SELECT count(*) FROM beta.occurrence WHERE enabled AND starts>clock_timestamp()").fetchone()==(0,),
          "restored future occurrences remain disabled")
    check(dict(admin.execute("SELECT state,count(*) FROM beta.slot GROUP BY state").fetchall())
          == {"sent":1,"uncertain":1,"cancelled":1}, "terminal receipt, quarantine and cancellation preserved")
    worker = connect(stack,db,"personal_worker")
    check(worker.execute("SELECT beta.acquire()").fetchone()==(True,), "worker in fresh epoch")
    worker.execute("SELECT beta.roll_forward()")
    check(admin.execute("SELECT count(*) FROM beta.occurrence WHERE starts>now() AND enabled").fetchone()==(0,),
          "rolling projection resurrected restored future work")
    if FRESH:
        reject_archived_grant(stack,db,admin,attestor,journal)
    admin.execute("UPDATE beta.authority SET enabled=false")
    denied(lambda:admin.execute("UPDATE beta.authority SET enabled=true"))
    print("PASS activation SIGKILLs=2 committed=1 transient_permits=0 replay_denied=1 burned_requests=1 restored_active=0 uncertain=1")


def reject_archived_grant(stack, database, admin, attestor, journal):
    global STAGE
    STAGE = "restored_unexpired_grant_after_activation"
    seed = _read_json(STATE,"archived-grant")
    restored = admin.execute("""SELECT g.authority_epoch::text,a.epoch::text,a.enabled,
           g.expires_at>clock_timestamp(),g.authorization_version
        FROM beta.lunar_qualification_grant g CROSS JOIN beta.authority a
        WHERE g.qualification_digest=%s AND g.profile_digest=%s""",(seed["receipt"],seed["profile"])).fetchall()
    check(len(restored)==1 and restored[0]==(seed["epoch"],journal.head["authority_epoch"],True,True,1)
          and restored[0][0]!=restored[0][1], "restored grant is unexpired but bound to the old epoch")
    publisher = connect(stack,database,"personal_lunar_publisher")
    reviewer = connect(stack,database,"personal_lunar_reviewer")
    lunar = JournalLunarAdministration(journal,attestor,reviewer,publisher)
    before = journal.head["sequence"]
    try:
        lunar.publish(seed["artifact"],seed["profile"],seed["receipt"],1)
    except errors.InsufficientPrivilege as error:
        check(error.diag.message_primary=="publication grant belongs to a different authority epoch",
              "publication denied specifically at the renewed epoch boundary")
    else:
        raise FixtureMismatch("archived grant published after epoch renewal")
    check(journal.head["sequence"]==before+1,"rejected attempt reached exact durable journal intent")
    row = admin.execute("""SELECT i.operation::text,i.epoch::text,i.intent_sha256,m.outcome
      FROM beta.journal_intent i LEFT JOIN beta.journal_operation m USING(operation)
      WHERE i.event='profile_publication'""").fetchall()
    check(len(row)==1 and row[0][1:]==(restored[0][1],journal.head["record_digest"],None),
          "restored epoch acquired exact intent without any publication marker")
    check(admin.execute("SELECT count(*) FROM beta.lunar_profile WHERE digest=%s",(seed["profile"],)).fetchone()==(0,),
          "denied old grant left no profile")
    journal.finish(row[0][0],"abort")
    check(DurableFixtureTip().read()==journal.head,"aborted probe did not lose independent custody")
    print("PASS archived_grant_restored=1 unexpired=1 renewed_epoch_denial=1 publication_markers=0 profiles_written=0")


def kill_activation(phase, token):
    with ExitStack() as stack:
        operator = connect(stack,"dincharya_recovery_fixture_receipt","personal_operator")
        with operator.transaction():
            result = operator.execute("SELECT beta.activate_recovered_epoch(%s,%s,%s,%s)",token).fetchone()
            check(result==(True,), "activation")
            if phase=="before-commit":
                os.kill(os.getpid(),signal.SIGKILL)
        os.kill(os.getpid(),signal.SIGKILL)


def upgrade(_):
    global STAGE
    STAGE = "populated_upgrade_retention"
    with ExitStack() as stack:
        db = "dincharya_personal_candidate"
        admin = connect(stack,db)
        with admin.transaction():
            admin.execute("SET LOCAL synchronous_commit=off")
            admin.execute("UPDATE beta.slot SET due=due WHERE false")
            check(admin.execute("SHOW synchronous_commit").fetchone()==("on",), "slot transaction forced WAL sync")
        counts = dict(admin.execute("SELECT state,count(*) FROM beta.slot GROUP BY state").fetchall())
        check(counts.get("sent")==1 and counts.get("uncertain")==1 and counts.get("pending",0)>1,
              "populated receipt and slot history")
        check(admin.execute("SELECT count(*) FROM beta.lunar_qualification_grant WHERE authority_epoch IS NULL").fetchone()
              ==(2,), "legacy grants retain no epoch")
        check(admin.execute("SELECT count(*) FROM beta.lunar_profile_withdrawal").fetchone()==(1,),
              "legacy withdrawal retained")
        epoch, = admin.execute("SELECT epoch FROM beta.authority").fetchone()
        gateway = connect(stack,db,"personal_gateway")
        worker = connect(stack,db,"personal_worker")
        attestor = connect(stack,db,"personal_journal_attestor")
        publisher = connect(stack,db,"personal_lunar_publisher")
        reviewer = connect(stack,db,"personal_lunar_reviewer")
        for cn in gateway,worker:
            check(cn.execute("SELECT beta.acquire()").fetchone()==(True,), "legacy role lease")
        admin.execute("GRANT personal_journal_delivery_test TO personal_gateway")
        STATE.mkdir(mode=0o700)
        journal = stack.enter_context(AuthorityJournal.create(STATE/"journal",os.urandom(32),authority_epoch=str(epoch)))
        transport = Recorder(101,102,allocate=lambda:25100)
        forbidden = lambda *_: (_ for _ in ()).throw(AssertionError("upgrade cannot send"))
        driver = JournalDelivery(journal,SyntheticPostgresDelivery(attestor,worker),forbidden,
                                  SyntheticTransportVerifier(os.urandom(32)))
        view = LiveReview(gateway,"synthetic upgrade signer for tests only",
                          SimpleNamespace(owner=101,bot=102,profile="daily"),transport,lambda *_:None)
        proposal, = admin.execute("SELECT id FROM beta.proposal WHERE request_id=25003").fetchone()
        cb = dict(id="synthetic-upgrade-callback",data="confirm/"+str(proposal),
                  message=dict(message_id=25003,chat={"id":101,"type":"private"},**{"from":{"id":102,"is_bot":True}}),
                  **{"from":{"id":101,"is_bot":False}})
        STAGE = "populated_legacy_bypass_denial"
        now = datetime.now(timezone.utc)
        denied(lambda:view.callback_update(25007,cb,now))
        denied(lambda:worker.execute("SELECT beta.recording_claim()"))
        denied(lambda:gateway.execute("SELECT beta.ui_decide_preference(101::bigint,102::bigint,%s,25004::bigint,true)",
                                      (str(uuid4()),)))
        check(admin.execute("SELECT state FROM beta.proposal WHERE id=%s",(proposal,)).fetchone()==("pending",),
              "legacy binary cannot decide populated preview")
        raw,q = prepare(now.astimezone(ZoneInfo("Asia/Kolkata")).date(),26)
        sd,qd = sha256(raw).hexdigest(),sha256(q).hexdigest()
        lunar = JournalLunarAdministration(journal,attestor,reviewer,publisher)
        denied(lambda:lunar.publish(raw.decode(),sd,qd,1))
        check(admin.execute("SELECT count(*) FROM beta.lunar_profile").fetchone()==(1,),
              "legacy grant cannot publish through journal wrapper")
        STAGE = "populated_compatibility"
        configure_recorded_recovery(view,journal,attestor,driver)
        view.callback_update(25008,cb,now)
        check(admin.execute("SELECT state FROM beta.proposal WHERE id=%s",(proposal,)).fetchone()==("active",),
              "reviewed adapter consumes preserved preview")
        check(admin.execute("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON s.occurrence=o.id WHERE o.rule=%s",
                            (proposal,)).fetchone()==(0,), "preserved silent offsets")
        check(admin.execute("SELECT count(*) FROM beta.journal_operation WHERE outcome='active'").fetchone()==(1,),
              "exactly one permitted new decision")
        print(f"PASS populated upgrade pending_slots={counts['pending']} sent=1 uncertain=1 legacy_grants=2 legacy_denials=4 new_decisions=1")


def algorithm(_):
    global STAGE
    from dincharya.segmented_journal import SegmentedJournal
    from test_lunar_algorithm import fixture_profile

    STAGE = "algorithm_profile_admission"
    with ExitStack() as stack:
        check(FRESH,"isolated fresh algorithm fixture")
        db = "dincharya_personal_candidate"
        admin = connect(stack,db)
        gateway,worker,attestor,operator,reviewer,publisher = (connect(stack,db,role) for role in ROLES)
        epoch, = admin.execute("SELECT epoch FROM beta.authority").fetchone()
        admin.execute("GRANT personal_journal_runtime TO personal_gateway,personal_worker,"
                      "personal_journal_attestor,personal_operator")
        for connection in (gateway,worker):
            check(connection.execute("SELECT beta.acquire()").fetchone()==(True,),"scoped journal ownership")
        STATE.mkdir(mode=0o700)
        journal = stack.enter_context(SegmentedJournal.create(STATE/"journal",os.urandom(32),authority_epoch=str(epoch)))
        witness=DurableFixtureTip()
        witness.initialize(journal.head)
        custody=RuntimeCustody(journal,witness,attestor,operator,
                              SimpleNamespace(record=lambda *_:None,authenticate=lambda *_:False))
        application=bind_runtime(gateway,worker,custody)
        lunar=JournalLunarAdministration(journal,attestor,reviewer,publisher)
        now=datetime.now(timezone.utc)
        today=now.astimezone(ZoneInfo("Asia/Kolkata")).date()
        expiry=(now+timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

        def publish(raw, qualification):
            profile, receipt=sha256(raw).hexdigest(),sha256(qualification).hexdigest()
            denied(lambda:gateway.execute("SELECT beta.journal_authorize_lunar(%s,%s,%s,1,%s)",
                                           (uuid4(),qualification.decode(),receipt,expiry)))
            denied(lambda:publisher.execute("SELECT beta.publish_qualified_lunar_unbound(%s,%s,%s,1)",
                                             (raw.decode(),profile,receipt)))
            check(lunar.authorize(qualification.decode(),receipt,1,expiry)==1,"admission with exact reviewed pins")
            lunar.publish(raw.decode(),profile,receipt,1)
            return profile

        direct=publish(*prepare(today,10))
        profiles=[]
        for ordinal in (11,26):
            engine,spec=fixture_profile(today,ordinal)
            profiles.append(publish(*engine.prepare(spec,today,today+timedelta(days=90),as_of=today)))
        check(admin.execute("SELECT count(*) FROM beta.lunar_profile WHERE artifact::jsonb->'provenance'->>'kind'='algorithm'").fetchone()
              ==(2,),"algorithm provenance preserved")
        check(admin.execute("SELECT count(*) FROM beta.lunar_profile WHERE digest=%s AND artifact::jsonb->'provenance'->>'kind' IS NULL",
                            (direct,)).fetchone()==(1,),"original independently reviewed class remains distinct")
        check(admin.execute("SELECT count(*) FROM beta.occurrence").fetchone()==(0,),"publication cannot schedule")

        STAGE="algorithm_approval_and_withdrawal"
        recorder=Recorder(101,102)
        review=LiveReview(gateway,"synthetic signed algorithm fixture",SimpleNamespace(owner=101,bot=102,profile="daily"),
                          recorder,lambda *_:None)
        review.journal_application=application
        review.algorithm_provenance=True
        def message_update(request,text):
            return dispatch_recorded(review,dict(update_id=request,message={
                "text":text,"date":int(now.timestamp()),"from":{"id":101,"is_bot":False},
                "chat":{"id":101,"type":"private"}}),now)

        message_update(41000,"Schedule yoga every Ekadashi at 6 AM for one hour; ordinary; Purnimanta; at start")
        check(admin.execute("SELECT count(*) FROM beta.proposal").fetchone()==(0,),"approval-mode clarification is read-only")
        check(message_update(41001,"first")=="preview","both-Paksha algorithm preview")
        message=recorder.messages[max(recorder.messages)]
        check("reviewed astronomical calculation" in message["text"] and "independently corroborated" not in message["text"],
              "owner receives exact algorithm provenance")
        keyboard=message["reply_markup"]["inline_keyboard"]
        callback=dict(id="fixture-algorithm-confirm",message=message,data=keyboard[0][0]["callback_data"],
                      **{"from":{"id":101,"is_bot":False}})
        review.callback_update(41002,callback,now)
        review.callback_update(41003,callback,now)
        check(admin.execute("SELECT count(*) FROM beta.occurrence WHERE enabled").fetchone()==(2,),
              "one approval for the two first dates and no duplicate on replay")
        def extra(request,title,hour):
            message_update(request,f"Schedule {title} every Ekadashi at {hour} AM for one hour; ordinary; Purnimanta; at start")
            check(message_update(request+1,"auto")=="preview","automatic bounded profile preview")
            preview=recorder.messages[max(recorder.messages)]
            action=dict(id=f"fixture-algorithm-{request}",message=preview,
                        data=preview["reply_markup"]["inline_keyboard"][0][0]["callback_data"],
                        **{"from":{"id":101,"is_bot":False}})
            review.callback_update(request+2,action,now)

        extra(41010,"overlapping activity",6)
        check(admin.execute("SELECT count(*) FROM beta.occurrence WHERE enabled").fetchone()==(2,),
              "overlap rolls back the full proposed automatic batch")
        extra(41020,"separate activity",8)
        worker.execute("SELECT beta.roll_forward()")
        worker.execute("SELECT beta.roll_forward()")
        check(admin.execute("SELECT count(*) FROM beta.occurrence WHERE enabled").fetchone()==(6,),
              "two first-only and four automatic occurrences without rolling duplicates")
        check(admin.execute("SELECT count(*) FROM beta.slot WHERE minutes=0").fetchone()==(6,),
              "one reminder per approved occurrence")
        check(lunar.withdraw(profiles[0],"9"*64),"algorithm profile withdrawal")
        worker.execute("SELECT beta.roll_forward()")
        check(admin.execute("SELECT count(*) FROM beta.occurrence WHERE enabled").fetchone()==(0,),
              "whole reviewed pair remains fenced on withdrawal")
        engine,spec=fixture_profile(today,12)
        _,qualification=engine.prepare(spec,today,today+timedelta(days=90),as_of=today)
        changed=json.loads(qualification)
        contract=json.loads(changed["algorithm_contract"])
        contract["guard_seconds"]=299
        changed["algorithm_contract"]=lunar_canonical(contract)
        tampered=canonical(changed)
        try:
            lunar.authorize(tampered.decode(),sha256(tampered).hexdigest(),1,expiry)
        except errors.RaiseException as error:
            check(error.diag.message_primary=="algorithm contract digest or encoding mismatch","tampered scope denied specifically")
        else:
            raise FixtureMismatch("tampered algorithm contract authorized")
        latest=journal.authority_snapshot().records[-1]
        check(latest["phase"]=="intent" and latest["event"]=="grant_authorization","exact rejected review is traceable")
        journal.finish(latest["operation_id"],"abort")
        check(witness.read()==journal.head,"exact durable algorithm journal tip")
        print("PASS algorithm_profiles=2 direct_profiles=1 first_only=2 automatic=4 at_start_slots=6 overlap_rollback=1 replay_duplicates=0 withdrawn_enabled=0 tampered_scope_denied=1")


def functional(_):
    global STAGE
    from dincharya.daily_live import dispatch
    from dincharya.daily_review import sign
    from dincharya.segmented_journal import SegmentedJournal

    STAGE = "recorded_owner_read_routes"
    with ExitStack() as stack:
        db = "dincharya_personal_candidate"
        admin = connect(stack,db)
        gateway,worker,attestor,operator = (connect(stack,db,role) for role in ROLES[:4])
        epoch, = admin.execute("SELECT epoch FROM beta.authority").fetchone()
        for session in (gateway,worker):
            check(session.execute("SELECT beta.acquire()").fetchone()==(True,),"exclusive gateway and worker")
        contender = connect(stack,db,"personal_worker")
        check(contender.execute("SELECT beta.acquire()").fetchone()==(False,),"competing worker denied")
        admin.execute("GRANT personal_journal_runtime TO personal_gateway,personal_worker,"
                      "personal_journal_attestor,personal_operator")
        STATE.mkdir(mode=0o700)
        journal=stack.enter_context(SegmentedJournal.create(STATE/"journal",os.urandom(32),authority_epoch=str(epoch)))
        witness=DurableFixtureTip()
        witness.initialize(journal.head)
        custody=RuntimeCustody(journal,witness,attestor,operator,
                              SimpleNamespace(record=lambda *_: None,authenticate=lambda *_:False))
        recorder=Recorder(101,102)
        historical=[]

        def lookup(question,details):
            historical.append(question)
            return "Pinned historical fixture · Delhi Panchang"

        approval=SimpleNamespace(owner=101,bot=102,profile="daily",start=0)
        review=LiveReview(gateway,"synthetic signed functional fixture",approval,recorder,lookup)
        review.journal_application=bind_runtime(gateway,worker,custody)
        transport=SimpleNamespace(approval=approval,callback_id=None)
        now=datetime.now(timezone.utc)
        start_id=32000
        visited=[]

        def relay(envelope,signature):
            check(signature==sign(review.key,"command",envelope),"signed relay intake")
            visited.append(envelope["nonce"])

        def unexpected_model(*args):
            raise FixtureMismatch("local or withheld request invoked the model")

        interpreter=SimpleNamespace(offer=unexpected_model)

        def deliver(**update):
            nonlocal start_id
            start_id+=1
            dispatch(review,transport,dict(update_id=start_id,**update),now,relay,interpreter)
            return start_id

        def message(text):
            key=deliver(message=dict(text=text,date=int(now.timestamp()),**{"from":{"id":101,"is_bot":False}},
                                     chat={"id":101,"type":"private"}))
            return key,recorder.messages[max(recorder.messages)]

        def resolve(preview,position,actor=101):
            keyboard=preview["reply_markup"].get("inline_keyboard")
            check(bool(keyboard) and len(keyboard[0])>position,"expected reviewed action controls")
            buttons=keyboard[0]
            return deliver(callback_query=dict(id=f"recorded-{start_id}",message=preview,
                                               data=buttons[position]["callback_data"],
                                               **{"from":{"id":actor,"is_bot":False}}))

        for command in ("/today","/upcoming","/rules","/help","/settings","/status",
                        "What's the date today?","Aaj mera schedule kya hai?","आज मेरी दिनचर्या क्या है?"):
            request,reply=message(command)
            check(str(request)==visited[-1] and bool(reply["text"]),"read route returns a signed reply")
            check(not reply["reply_markup"].get("inline_keyboard"),"read route did not create an approval")
        _,reply=message("/panchang 6 December 2023")
        check(len(historical)==1 and "Delhi Panchang" in reply["text"],"historical request reached calendar read")

        STAGE = "recorded_civil_recurrence_and_conflict"
        samples=(("Schedule Focus tomorrow from 06:00 to 07:00; at start and 15 minutes before","once",60,[0,15]),
                 ("Schedule Reading daily at 08:30; none","daily",None,[]),
                 ("Book a meeting every Monday at 10 AM","weekly",None,[]),
                 ("Schedule Checkpoint every year on 12-15 at 18:30; none","yearly",None,[]))
        active=[]
        for command,freq,duration,offsets in samples:
            request,preview=message(command)
            row=admin.execute("SELECT id,state,frequency,duration_minutes,offsets FROM beta.proposal WHERE request_id=%s",
                              (request,)).fetchone()
            check(row is not None and row[1:]==("pending",freq,duration,offsets),"civil preview preserves rule parameters")
            earlier=len(visited)
            resolve(preview,0,actor=303)
            check(len(visited)==earlier,"foreign callback excluded before signed relay")
            resolve(preview,0)
            check(admin.execute("SELECT state FROM beta.proposal WHERE id=%s",(row[0],)).fetchone()==("active",),
                  "approved recurrence becomes active exactly once")
            active.append(row[0])
        check(admin.execute("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON s.occurrence=o.id WHERE o.rule=%s",
                            (active[0],)).fetchone()==(2,),"two distinct reminder slots")
        check(admin.execute("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON s.occurrence=o.id WHERE o.rule=%s",
                            (active[1],)).fetchone()==(0,),"silent recurring activity has zero slots")
        _,rules=message("/rules")
        first_actions=rules["reply_markup"]["inline_keyboard"][0]
        check([button["text"] for button in first_actions]==["Modify 1","Cancel 1"],"revision-bound rule buttons")
        request,preview=message("Schedule Conflict tomorrow from 06:15 to 06:45; none")
        resolve(preview,0)
        check(admin.execute("SELECT count(*) FROM beta.proposal WHERE state='active' AND request_id=%s",(request,)).fetchone()==(0,),
              "overlapping interval cannot become active")

        STAGE = "recorded_direct_modify"
        _,preview=message(f"/modify {active[2]} Schedule Meeting changed tomorrow at 11:10; none")
        resolve(preview,0)
        check(admin.execute("SELECT state FROM beta.proposal WHERE id=%s",(active[2],)).fetchone()==("cancelled",),
              "direct relative replacement disables original rule")

        STAGE = "recorded_revision_bound_duration_replacement"
        _,rules=message("/rules")
        choices=rules["reply_markup"]["inline_keyboard"]
        row=next(buttons for buttons in choices if review.rule_actions[buttons[0]["callback_data"]][3]==active[0])
        deliver(callback_query=dict(id="recorded-select-duration",message=rules,data=row[0]["callback_data"],
                                    **{"from":{"id":101,"is_bot":False}}))
        request,preview=message("Replace with Schedule Focus changed tomorrow at 07:10 for one hour; none")
        check(admin.execute("SELECT duration_minutes FROM beta.proposal WHERE request_id=%s",(request,)).fetchone()==(60,),
              "duration replacement retains explicit duration")
        resolve(preview,0)
        check(admin.execute("SELECT count(*) FROM beta.occurrence WHERE rule=%s AND enabled",(active[0],)).fetchone()==(0,),
              "reviewed replacement disables original occurrence")
        STAGE = "recorded_reviewed_cancellation"
        _,preview=message(f"/cancel {active[1]}")
        resolve(preview,1)
        check(admin.execute("SELECT state FROM beta.proposal WHERE id=%s",(active[1],)).fetchone()==("active",),
              "rejected cancellation preserves schedule")
        _,preview=message(f"/cancel {active[1]}")
        resolve(preview,0)
        check(admin.execute("SELECT state FROM beta.proposal WHERE id=%s",(active[1],)).fetchone()==("cancelled",),
              "reviewed cancellation applied")
        STAGE = "recorded_reviewed_settings"
        _,preview=message("/settings set default_duration 45")
        resolve(preview,0)
        revision,values=admin.execute("SELECT revision,settings FROM beta.preference_revision ORDER BY revision DESC LIMIT 1").fetchone()
        check(revision==1 and values["default_duration"]==45,"settings review persisted one revision")

        STAGE = "recorded_clarification_and_lunar_boundaries"
        starts=admin.execute("SELECT count(*) FROM beta.proposal").fetchone()[0]
        for phrasing in ("Schedule Study tomorrow", "Schedule a fast every Ekadashi at 6 AM",
                         "Schedule yoga every Ekadashi at 6 AM", "Don't schedule yoga tomorrow"):
            _,reply=message(phrasing)
            if phrasing=="Schedule Study tomorrow":
                check("What time" in reply["text"],"known missing start time gets targeted clarification")
            check(not reply["reply_markup"].get("inline_keyboard"),"ambiguous or withheld request has no approval")
        check(admin.execute("SELECT count(*) FROM beta.proposal").fetchone()==(starts,),"zero unsupported proposals")
        check(review.handle({"command":{},"timestamp":int(now.timestamp()),"nonce":"1"},"0"*64,now)=="denied",
              "forged relay signature denied")
        check(witness.read()==journal.head,"durable final head")
        print("PASS signed reads=10 civil_recurrences=4 reminder_slots=2 silent_slots=0 overlap_denied=1 "
              "replacements=2 rejected_cancel=1 approved_cancel=1 preference_revision=1 model_calls=0 unsupported_proposals=0")


if __name__ == "__main__":
    try:
        check(version("psycopg")=="3.2.13","reviewed psycopg pin")
        phase = sys.argv[1]
        if phase in ("before-commit","after-commit"):
            epoch, gen, sha, owner = sys.argv[2:]
            kill_activation(phase,(epoch,int(gen),sha,owner))
        elif phase in ("relay-first","relay-restart"):
            import native_daily_relay
            STAGE=phase
            native_daily_relay.run(phase=="relay-first")
        elif phase.startswith("publication-"):
            import native_calendar_publication as publication
            STAGE=phase
            if phase=="publication-renew":
                publication.renew(sys.argv[2])
            else:
                {"publication-seed":publication.seed,"publication-finish":publication.finish,
                 "publication-maintenance":publication.maintenance,"publication-restored":publication.restored}[phase]()
        elif phase == "key-replacement":
            import native_journal_replacement
            STAGE=phase
            native_journal_replacement.run(sys.argv[2])
        elif phase in ("cutover","cutover-renew","cutover-park"):
            import native_planned_cutover
            STAGE=phase
            if phase=="cutover-renew":
                native_planned_cutover.renew(sys.argv[2])
            else:
                native_planned_cutover.run(sys.argv[2],park=phase=="cutover-park")
        elif phase.startswith("ops-"):
            import native_operational_checkpoint as ops
            STAGE=phase
            {"ops-provision":ops.provision,"ops-checkpoint":ops.checkpoint,"ops-restored":ops.restored}[phase](None)
        else:
            {"send":send,"recover":recover,"upgrade":upgrade,"provision":provision,"functional":functional,
             "seed-grant":seed_archived_grant,"algorithm":algorithm}[phase](
                sys.argv[2] if len(sys.argv)>2 else None)
    except FixtureMismatch as exc:
        print(f"FAIL python_stage={STAGE} assertion={exc}")
        raise SystemExit(1)
    except Exception as exc:
        frames = ":".join(f"{Path(f.filename).name}.{f.name}.{f.lineno}" for f in traceback.extract_tb(exc.__traceback__)
                          if "/repo/" in f.filename)
        response=getattr(exc,"response",None)
        status=getattr(response,"status_code",None)
        print(f"FAIL python_stage={STAGE} exception={type(exc).__name__} SQLSTATE={getattr(exc,'sqlstate',None)} HTTP={status} {frames}")
        raise SystemExit(1)
