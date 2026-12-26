"""Disposable, populated PG17 tests using actual production role boundaries."""
from contextlib import ExitStack

from hashlib import sha256
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time
from uuid import uuid4

from psycopg import Error, sql

from dincharya.authority_journal import InvalidTransition, _atomic_write, canonical
from dincharya.journal_runtime import RuntimeCustody, bind_runtime
from dincharya.operational_custody import FileHeadCustody, FileReceiptCustody
from dincharya.planned_cutover import PlannedCutover, assert_daily_binding, plan_bytes
from dincharya.segmented_journal import SegmentedJournal
from native_recovery_receipt import connect, role_proof, check

DB = "dincharya_personal_candidate"
BASE = Path("/fixture-custody")
REV = "e"*40
HOST = "44c1ef83-c50e-4ecc-8f19-4b112bc40f29"
STATEMENT = "SELECT beta.commit_cutover(%s,%s,%s)"


def denied(call, states=("42501",)):
    try:
        call()
    except Error as exc:
        check(exc.sqlstate in states,"unexpected SQLSTATE "+str(exc.sqlstate))
    except InvalidTransition:
        pass
    else:
        check(False,"unexpected permission or transition success")


def cutover_kill(position, args):
    proc = subprocess.Popen([sys.executable,"-B",__file__,position,*map(str,args)],
                            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:
        check(select.select([proc.stdout],[],[],10)[0] and proc.stdout.readline()==b"ready\n","crash injection ready")
    finally:
        if proc.poll() is None:
            proc.kill()
        result=proc.wait(10)
    check(result==-9,"SIGKILL outcome")


def child(position,args):
    with ExitStack() as stack:
        cn=connect(stack,DB,"personal_cutover_executor")
        if position=="before":
            cn.execute("BEGIN")
        cn.execute(STATEMENT,args)
        print("ready",flush=True)
        time.sleep(30)


def candidate(journal, reviewer, archive, expires, opens):
    prior,=reviewer.execute("SELECT beta.cutover_baseline()").fetchone()
    approval=canonical(dict(owner=101,bot=102,bot_username="CutoverFixtureBot",revision=REV,host=HOST,
                            profile="daily",start=opens,end=opens+604800,commands=[]))
    proof=canonical(dict(archive_sha256=archive,history_sha256=prior["history_sha256"],restored=True))
    raw=plan_bytes(prior,approval,REV,HOST,archive,proof,expires)
    return PlannedCutover(journal,BASE/"parked",BASE/"archives",raw,sha256(raw).hexdigest(),str(uuid4()),proof),proof


def run(archive_digest, *, park=False):
    with ExitStack() as stack:
        admin=connect(stack,DB)
        roles=("personal_cutover_reviewer","personal_cutover_executor")
        for role in roles:
            admin.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(role_proof(role))))
        admin.execute("GRANT personal_journal_runtime TO personal_gateway,personal_worker,personal_journal_attestor,personal_operator")
        reviewer,executor=(connect(stack,DB,role) for role in roles)
        check(admin.execute("""SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.roleid
              WHERE r.rolname IN ('personal_recovery_activation_test','personal_journal_delivery_test','personal_lunar_test_authority')""").fetchone()==(0,),
              "no synthetic memberships")
        assert admin.execute("SELECT count(*) FROM beta.occurrence").fetchone()==(800,)
        assert admin.execute("SELECT count(*) FROM beta.slot WHERE state='pending'").fetchone()==(800,)
        def kept():
            return admin.execute("""SELECT
                (SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.proposal t),
                (SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.occurrence t),
                (SELECT jsonb_agg(ARRAY[id,occurrence,minutes] ORDER BY id) FROM beta.slot),
                (SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.ui_call t),
                (SELECT to_jsonb(t) FROM beta.live_release t),
                (SELECT to_jsonb(t) FROM beta.authority t)""").fetchone()
        initial=kept()
        root, tip_path, receipt_path=(BASE/name for name in ("parked","tip","receipts"))
        for path in root,tip_path,receipt_path:
            path.mkdir(mode=0o700)
        _atomic_write(root,"STOP",b"")
        _atomic_write(tip_path,"custody.lock",b"")
        baseline,=reviewer.execute("SELECT beta.cutover_baseline()").fetchone()
        cli_root=BASE/"cli"
        cli_root.mkdir(mode=0o700)
        _atomic_write(cli_root,"personal_cutover_reviewer.pgpass",
                      f"*:5432:{DB}:personal_cutover_reviewer:{role_proof('personal_cutover_reviewer')}\n".encode())
        probe=subprocess.run([sys.executable,"-B","scripts/daily-cutover.py","baseline",
            "--state",str(root),"--custody",str(cli_root),"--journal",str(BASE/"journal"),
            "--tip",str(tip_path),"--archive",str(BASE/"archives"),"--socket","/var/run/postgresql",
            "--revision",REV,"--host",HOST],capture_output=True,timeout=10)
        check(probe.returncode==0 and json.loads(probe.stdout)==baseline,"attended CLI passfile baseline")

        key=os.urandom(32)
        _atomic_write(root,"key",key)
        journal=stack.enter_context(SegmentedJournal.create(BASE/"journal",key,authority_epoch=baseline["epoch"]))
        _atomic_write(tip_path,"head.json",canonical(journal.head))
        tip=FileHeadCustody(tip_path)
        journal.bind_tip_custodian(tip)
        receipt=FileReceiptCustody(receipt_path,os.urandom(32))

        now=int(time.time())
        expiring,_=candidate(journal,reviewer,archive_digest,now+2,now+3)
        expiring.prepare(reviewer)
        time.sleep(max(0,now+2.1-time.time()))
        denied(lambda:expiring.commit(executor))
        expiring.cancel(reviewer)
        denied(lambda:expiring.commit(executor))

        now=int(time.time())
        cutover,proof=candidate(journal,reviewer,archive_digest,now+12,now+13)
        denied(lambda:PlannedCutover(journal,root,BASE/"archives",cutover.raw+b" ",cutover.digest,str(cutover.operation),proof))
        wrong_target=json.loads(cutover.raw)
        wrong_target["baseline"]["database_oid"]="0"
        wrong_raw=canonical(wrong_target)
        denied(lambda:reviewer.execute("SELECT beta.review_cutover(%s,%s,%s,%s)",
             (uuid4(),wrong_raw.decode(),sha256(wrong_raw).hexdigest(),"f"*64)))
        cutover.prepare(reviewer)
        intent,last=cutover._record()
        check(last["previous_digest"]!="0"*64 and last["evidence"]["archive_sha256"]==archive_digest
              and last["evidence"]["history_sha256"]==baseline["history_sha256"] and tip.read()==journal.head,
              "genesis lineage and exact baseline archive evidence")
        with ExitStack() as session:
            gateway=connect(session,DB,"personal_gateway")
            check(gateway.execute("SELECT beta.acquire()").fetchone()==(True,),"competing gateway acquired")
            denied(lambda:cutover.commit(executor))
            denied(lambda:gateway.execute("UPDATE beta.authority SET enabled=false"))
        with ExitStack() as session:
            worker=connect(session,DB,"personal_worker")
            check(worker.execute("SELECT beta.acquire()").fetchone()==(True,),"competing worker acquired")
            denied(lambda:cutover.commit(executor))
        denied(lambda:cutover.commit(reviewer))
        denied(lambda:cutover.prepare(executor))
        denied(lambda:executor.execute(STATEMENT,(cutover.operation,cutover.digest,"0"*64)),("P0002",))
        args=cutover.operation,cutover.digest,intent
        cutover_kill("before",args)
        check(reviewer.execute("SELECT beta.cutover_committed(%s,%s,%s)",args).fetchone()==(False,),"precommit rollback")
        cutover_kill("after",args)
        check(reviewer.execute("SELECT beta.cutover_committed(%s,%s,%s)",args).fetchone()==(True,),"persistent commit")
        denied(lambda:cutover.commit(executor))
        denied(lambda:cutover.cancel(reviewer))
        with ExitStack() as session:
            gateway=connect(session,DB,"personal_gateway")
            denied(lambda:assert_daily_binding(gateway,journal,cutover.plan["approval_sha256"]))
        cutover.finish(reviewer)
        cutover.finish(reviewer)
        check(kept()==initial,"byte-equivalent release, authority, schedules, approvals, and identities")
        print("PASS legacy=0001-0007 schedules=2 expired=1 occurrences=800 slots=800 cursor=4567 "
              "expiry=denied alteration=denied wrong_database=denied replay=denied lock_denials=2 SIGKILL_before=rollback SIGKILL_after=reconciled")

        if park:
            return

        def gate(gateway,pin,op,arg=None):
            return gateway.execute("SELECT beta.journal_live_gate(101,102,%s,'daily',%s,%s)",(pin,op,arg)).fetchone()

        time.sleep(max(0,cutover.plan["opens"]-time.time()+0.01))
        with ExitStack() as runtime:
            gateway,worker,attestor,operator=(connect(runtime,DB,role) for role in
                ("personal_gateway","personal_worker","personal_journal_attestor","personal_operator"))
            pin=cutover.plan["approval_sha256"]
            application=bind_runtime(gateway,worker,RuntimeCustody(journal,tip,attestor,operator,receipt,pin))
            for conn in gateway,worker:
                check(conn.execute("SELECT beta.acquire()").fetchone()==(True,),"exclusive runtime locks")
            assert_daily_binding(gateway,journal,pin)
            denied(lambda:gate(gateway,"a"*64,"start"))
            denied(lambda:gate(gateway,pin,"check"),("P0001",))
            check(gate(gateway,pin,"start")== (4567,),"initial cursor carried")
            denied(lambda:gate(gateway,pin,"ack",4566),("P0001",))
            gate(gateway,pin,"ack",5678)
            check(gate(gateway,pin,"check")==(5678,),"ack advances")
            rule,=admin.execute("SELECT id FROM beta.proposal WHERE request_id=1").fetchone()
            check(application.decide(101,102,rule,11,True) is None,"consumed legacy callback has no new decision")
            sent=[]
            def fake(method,body):
                check(gate(gateway,pin,"reminder")== (5678,) and method=="sendMessage","approved delivery")
                sent.append(method)
                return {"ok":True,"result":{"from":{"id":102,"is_bot":True},"chat":{"id":101,"type":"private"},
                                            "message_id":99,"text":body["text"]}}
            deliver=RuntimeCustody(journal,tip,attestor,operator,receipt,pin).worker(worker,fake,101,102)
            deliver()
            deliver()
            check(sent==["sendMessage"],"exactly one due delivery")
            check(admin.execute("SELECT count(*) FROM beta.slot WHERE state='cancelled'").fetchone()==(3,),
                  "three old reminders cancelled by catch-up rule")
        print("PASS old_activation=denied consumed_callback=denied fake_sends=1 paired_receipts=1 "
              "old_slots_cancelled=3 cursor=5678")

        admin.execute("UPDATE beta.slot SET state='uncertain' WHERE id=(SELECT min(id) FROM beta.slot WHERE state='pending')")
        check(kept()==initial,"original identities and approval history survived delivery")


def renew(archive_digest):
    with ExitStack() as stack:
        admin=connect(stack,DB)
        reviewer=connect(stack,DB,"personal_cutover_reviewer")
        executor=connect(stack,DB,"personal_cutover_executor")
        tip=FileHeadCustody(BASE/"tip")
        journal=stack.enter_context(SegmentedJournal.open(BASE/"journal",(BASE/"parked/key").read_bytes(),
                                                         trusted_head=tip.read()))
        journal.bind_tip_custodian(tip)
        first_pin,first_archive=admin.execute("SELECT digest,archive_sha256 FROM beta.cutover_release").fetchone()
        now=int(time.time())
        reused,_=candidate(journal,reviewer,first_archive,now+10,now+15)
        reused.prepare(reviewer)
        denied(lambda:reused.commit(executor))
        reused.cancel(reviewer)
        renewal,_=candidate(journal,reviewer,archive_digest,now+11,now+16)
        renewal.prepare(reviewer)
        renewal.commit(executor)
        renewal.finish(reviewer)
        with ExitStack() as runtime:
            gateway=connect(runtime,DB,"personal_gateway")
            worker=connect(runtime,DB,"personal_worker")
            assert_daily_binding(gateway,journal,renewal.plan["approval_sha256"])
            denied(lambda:assert_daily_binding(gateway,journal,first_pin))
            for conn in gateway,worker:
                check(conn.execute("SELECT beta.acquire()").fetchone()==(True,),"exclusive renewal locks")
            check(worker.execute("SELECT beta.recording_ready()").fetchone()==(False,),"uncertain delivery startup fence")
        check(admin.execute("SELECT count(*) FROM beta.occurrence").fetchone()==(800,),
              "original occurrences survived renewal")
        check(admin.execute("SELECT count(*),max(initial_cursor) FROM beta.cutover_release").fetchone()==(2,5678),
              "second release carried cursor")
        check(admin.execute("SELECT count(*) FROM beta.slot WHERE state='uncertain'").fetchone()==(1,),
              "uncertain reminder retained")
        print("PASS renewal=1 reused_archive=denied cursor=5678 uncertain_preserved=1 uncertain_startup=fenced")


if __name__=="__main__":
    child(sys.argv[1],sys.argv[2:])
