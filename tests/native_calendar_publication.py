"""Native publication, exact grant abandonment, renewal and maintenance."""
from contextlib import ExitStack, contextmanager
from datetime import datetime, time as day_time, timezone, timedelta
from hashlib import sha256
import json, os, select, subprocess, sys, time
from uuid import uuid4

import psycopg
from dincharya.authority_journal import InvalidTransition, _atomic_write, canonical, record_bytes
from dincharya.checkpoint_pg import ParkedPostgres, daily, health, scrub_parked
from dincharya.daily_checkpoint import IST,_identity
from dincharya.journal_operations import JournalOperations, _binding
from dincharya.journal_runtime import JournalLunarAdministration
from dincharya.operational_custody import FileHeadCustody
from dincharya.planned_cutover import assert_daily_binding
from dincharya.segmented_journal import SegmentedJournal
from native_operational_checkpoint import connect_for_health
from native_planned_cutover import BASE,DB,candidate,denied
from native_recovery_receipt import check,connect

PARK=BASE/"parked"
JOURNAL=BASE/"replacement-journal"
TIP=BASE/"replacement-tip"
PUB=BASE/"publication"
HEX="b"*64


def load(convention,ordinal):
    p,q=((BASE/"bundles"/f"{convention}-{ordinal:02d}.{suffix}").read_bytes()
         for suffix in ("profile","qualification"))
    return p,q,sha256(p).hexdigest(),sha256(q).hexdigest()


def expiry():
    return (datetime.now(timezone.utc)+timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")


def publish(api, convention, ordinal):
    p,q,pin,qual=load(convention,ordinal)
    check(api.authorize(q.decode(),qual,1,expiry())==1,"first exact grant")
    api.publish(p.decode(),pin,qual,1)


def open_journal(stack):
    tip=FileHeadCustody(TIP)
    key=(PARK/"replacement-test.key").read_bytes()
    journal=stack.enter_context(SegmentedJournal.open(JOURNAL,key,trusted_head=tip.read()))
    journal.bind_tip_custodian(tip)
    return journal,tip,key


def history(admin):
    return admin.execute("""SELECT
     (SELECT jsonb_agg(to_jsonb(p) ORDER BY id) FROM beta.proposal p),
     (SELECT jsonb_agg(to_jsonb(o) ORDER BY id) FROM beta.occurrence o),
     (SELECT jsonb_agg(to_jsonb(s) ORDER BY id) FROM beta.slot s),
     (SELECT jsonb_agg(to_jsonb(u) ORDER BY id) FROM beta.ui_call u),
     (SELECT jsonb_agg(to_jsonb(r) ORDER BY epoch) FROM beta.live_release r)""").fetchone()


def historical_profiles(admin):
    return admin.execute("""SELECT
      (SELECT jsonb_agg(to_jsonb(p) ORDER BY digest) FROM beta.lunar_profile p WHERE convention='amanta'),
      (SELECT jsonb_agg(to_jsonb(g) ORDER BY qualification_digest,authorization_version)
       FROM beta.lunar_qualification_grant g JOIN beta.lunar_profile p ON p.digest=g.profile_digest
       WHERE p.convention='amanta')""").fetchone()


def record_hash(value):
    return sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()


def connections(stack):
    return tuple(connect(stack,DB,role) for role in
        ("personal_journal_attestor","personal_lunar_reviewer","personal_lunar_publisher","personal_operator"))


def seed():
    PUB.mkdir(mode=0o700)
    with ExitStack() as stack:
        journal,tip,_=open_journal(stack)
        admin=connect(stack,DB)
        attestor,reviewer,publisher,_=connections(stack)
        api=JournalLunarAdministration(journal,attestor,reviewer,publisher)
        for ordinal in range(1,31):
            publish(api,"amanta",ordinal)
        groups=[(json.loads(load("amanta",i)[1]),json.loads(load("purnimanta",i)[1])) for i in range(1,31)]
        check(sum(a["candidate_sha256"]==b["candidate_sha256"] and a["profile_sha256"]!=b["profile_sha256"]
                  for a,b in groups)==15,"exact prior collision count")
        _,q,pin,qual=load("purnimanta",1)
        exp=expiry()
        op=str(uuid4())
        try:
            api.reviews.execute("grant_authorization",dict(profile_sha256=pin,qualification_sha256=qual,authorization_version=1),
                dict(candidate_sha256=json.loads(q)["candidate_sha256"],expires_at=exp),(q.decode(),qual,1,exp),operation_id=op)
        except psycopg.errors.UniqueViolation as error:
            check(error.diag.constraint_name=="lunar_qualification_grant_candidate_digest_authorization_ve_key",
                  "reproduced exact production constraint")
        else:
            check(False,"legacy uniqueness did not reproduce")
        original,last=journal.operation(op)
        intent_sha=sha256(record_bytes(original)).hexdigest()
        check(last["phase"]=="intent" and tip.read()==journal.head,"original attestation pending at retained tip")
        check(admin.execute("SELECT event,epoch::text,intent_sha256,binding_text FROM beta.journal_intent WHERE operation=%s",
                           (op,)).fetchone()==("grant_authorization",original["authority_epoch"],intent_sha,_binding(original)),
              "marker matched journal and exact attestation")
        check(attestor.execute("SELECT beta.journal_operation_outcome(%s,%s,%s)",(op,original["authority_epoch"],intent_sha)).fetchone()==(None,),
              "no operation marker committed")
        _atomic_write(PUB,"incident",canonical(dict(operation=op,intent_sha=intent_sha,expiry=exp,
                            history=record_hash(history(admin)),profiles=record_hash(historical_profiles(admin)))))
    print("PASS original case SQLSTATE=23505 published_amanta=30 purnimanta=0 shared_evidence=15 exact_attestation=1 committed_marker=0")


def process_boundary(mode, args):
    proc=subprocess.Popen([sys.executable,"-B",__file__,"kill",mode,*args],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:
        check(select.select([proc.stdout],[],[],10)[0] and proc.stdout.readline()==b"ready\n","crash cutpoint ready")
    finally:
        if proc.poll() is None: proc.kill()
        rc=proc.wait(10)
    check(rc==-9,"SIGKILL confirmed")


def child(mode,args):
    with ExitStack() as stack:
        operator=connect(stack,DB,"personal_operator")
        if mode=="before": operator.execute("BEGIN")
        operator.execute("SELECT beta.abandon_lunar_grant(%s,%s,%s,%s)",args)
        print("ready",flush=True)
        time.sleep(30)


def negative_publications(admin):
    """Roll back every negative probe, including its synthetic DB attestation."""
    p,q,pin,qual=load("purnimanta",1)
    other=load("amanta",1)[3]
    other_profile,other_qualification,cross,cross_qualification=load("purnimanta",2)

    def attest(op,event,obj,evidence):
        binding=canonical(dict(object=obj,evidence=evidence)).decode()
        admin.execute("""INSERT INTO beta.journal_intent
          SELECT %s,%s,epoch,%s,%s,%s FROM beta.authority""",
          (op,event,sha256(str(op).encode()).hexdigest(),binding,sha256(binding.encode()).hexdigest()))

    for kind,reason in (
        ("duplicate","lunar publication replay or withdrawn profile"),
        ("forged","lunar artifact digest or encoding mismatch"),
        ("mismatch","publication grant belongs to a different authority epoch"),
        ("expired","current exact lunar publication authorization required"),
        ("withdrawn","lunar publication replay or withdrawn profile"),
        ("cross_epoch","publication grant belongs to a different authority epoch"),
    ):
        try:
            with admin.transaction():
                op=uuid4()
                target,qd,version,body=pin,qual,1,p
                if kind=="forged": body=p+b" "
                if kind=="mismatch": qd=other
                if kind in ("expired","cross_epoch"):
                    # An exact fixture grant with an unavailable reviewed epoch or expired window.
                    qd=cross_qualification
                    target=cross
                    body=other_profile
                    version=2
                    if kind=="cross_epoch":
                        admin.execute("SET LOCAL session_replication_role=replica")
                    admin.execute("""INSERT INTO beta.lunar_qualification_grant
                        (qualification_digest,profile_digest,candidate_digest,artifact,expires_at,
                         authorization_version,authorized_at,authority_epoch)
                        SELECT %s,%s,%s,%s,now()+%s::interval,2,now()-interval '1 hour',
                        CASE WHEN %s THEN gen_random_uuid() ELSE epoch END FROM beta.authority""",
                        (qd,target,json.loads(other_qualification)["candidate_sha256"],other_qualification.decode(),"-1 second" if kind=="expired" else "1 minute",kind=="cross_epoch"))
                    if kind=="cross_epoch":
                        admin.execute("SET LOCAL session_replication_role=origin")
                if kind=="withdrawn":
                    withdrawal=uuid4()
                    attest(withdrawal,"profile_withdrawal",dict(profile_sha256=pin),dict(reason_sha256=HEX))
                    admin.execute("SET LOCAL SESSION AUTHORIZATION personal_lunar_publisher")
                    check(admin.execute("SELECT beta.journal_withdraw_lunar(%s,%s,%s)",(withdrawal,pin,HEX)).fetchone()==(True,),
                          "exact reviewed withdrawal")
                    admin.execute("RESET SESSION AUTHORIZATION")
                attest(op,"profile_publication",dict(profile_sha256=target,qualification_sha256=qd,authorization_version=version),{})
                admin.execute("SET LOCAL SESSION AUTHORIZATION personal_lunar_publisher")
                admin.execute("SELECT beta.journal_publish_lunar(%s,%s,%s,%s,%s)",(op,body.decode(),target,qd,version))
                check(False,"unexpected publication success")
        except psycopg.Error as exc:
            if exc.diag.message_primary!=reason:
                print("FAIL negative subcase",kind,"SQLSTATE",exc.sqlstate,"constraint",
                      exc.diag.constraint_name or "none",flush=True)
                check(False,"unexpected rejection")
    print("PASS duplicate, forged, mismatched, expired, withdrawn and cross-epoch publications rejected")


def finish():
    case=json.loads((PUB/"incident").read_bytes())
    with ExitStack() as stack:
        journal,tip,_=open_journal(stack)
        admin=connect(stack,DB)
        attestor,reviewer,publisher,operator=connections(stack)
        api=JournalLunarAdministration(journal,attestor,reviewer,publisher)
        op=case["operation"]
        epoch=journal.head["authority_epoch"]
        with ExitStack() as runtime:
            gateway=connect(runtime,DB,"personal_gateway")
            pin,=admin.execute("SELECT digest FROM beta.cutover_release ORDER BY generation DESC LIMIT 1").fetchone()
            denied(lambda:assert_daily_binding(gateway,journal,pin))
        args=(op,epoch,case["intent_sha"],HEX)
        denied(lambda:reviewer.execute("SELECT beta.abandon_lunar_grant(%s,%s,%s,%s)",args))
        denied(lambda:operator.execute("SELECT beta.abandon_lunar_grant(%s,%s,%s,%s)",(op,epoch,"f"*64,HEX)))
        process_boundary("before",args)
        check(admin.execute("SELECT count(*) FROM beta.journal_grant_abort").fetchone()==(0,),"abort rolled back on SIGKILL")
        process_boundary("after",args)
        check(admin.execute("SELECT count(*) FROM beta.journal_grant_abort").fetchone()==(1,),"abort durable on SIGKILL")
        _,q,_,qual=load("purnimanta",1)
        denied(lambda:reviewer.execute("SELECT beta.journal_authorize_lunar(%s,%s,%s,1,%s)",
                                      (op,q.decode(),qual,case["expiry"])))
        ops=JournalOperations(journal,attestor,operator)
        denied(lambda:ops.resolve_failed_grant(op,"f"*64,PARK))
        check(ops.resolve_failed_grant(op,HEX,PARK)=="aborted", "resume exact durable abort")
        check(ops.resolve_failed_grant(op,HEX,PARK)=="aborted", "same review idempotent")
        check(journal.operation(op)[1]["phase"]=="abort" and tip.read()==journal.head,"append-only abort")
        for ordinal in range(1,31):
            publish(api,"purnimanta",ordinal)
        check(admin.execute("SELECT convention,count(*),count(DISTINCT ordinal) FROM beta.lunar_profile GROUP BY 1 ORDER BY 1").fetchall()
              ==[("amanta",30,30),("purnimanta",30,30)],"all 60 published")
        check(record_hash(historical_profiles(admin))==case["profiles"],"all first 30 profiles and grants preserved")
        check(record_hash(history(admin))==case["history"],"schedule, slots, review and cursor identities preserved")
        check(admin.execute("""SELECT count(*) FROM beta.journal_intent i
          LEFT JOIN beta.journal_operation o USING(operation) LEFT JOIN beta.journal_grant_abort a USING(operation)
          WHERE o.operation IS NULL AND a.operation IS NULL""").fetchone()==(0,),"no unresolved database attestations")
        negative_publications(admin)
        print("PASS profiles=60 existing_30_unchanged=True collisions=15 replay_abandoned=denied SIGKILL_before=rollback SIGKILL_after=reconciled")


def renew(archive):
    with ExitStack() as stack:
        journal,_,_=open_journal(stack)
        reviewer,executor=(connect(stack,DB,role) for role in ("personal_cutover_reviewer","personal_cutover_executor"))
        now=int(time.time())
        cut,_=candidate(journal,reviewer,archive,now+45,now+60)
        cut.prepare(reviewer)
        cut.commit(executor)
        cut.finish(reviewer)
        with ExitStack() as runtime:
            gateway=connect(runtime,DB,"personal_gateway")
            assert_daily_binding(gateway,journal,cut.plan["approval_sha256"])
            denied(lambda:assert_daily_binding(gateway,journal,cut.plan["baseline"]["prior_digest"]))
        admin=connect(stack,DB)
        check(admin.execute("SELECT count(*),min(initial_cursor) FROM beta.cutover_release").fetchone()==(3,4567),
              "renewal of previously replaced parked release carries cursor")
        check(admin.execute("SELECT count(*) FROM beta.cutover_progress WHERE started").fetchone()==(0,),
              "all release authorizations remain parked")
    print("PASS verified fresh archive and revised seven-day renewal, cursor=4567 transport=0")


if __name__=="__main__":
    child(sys.argv[2],sys.argv[3:])


def maintenance():
    with ExitStack() as stack:
        journal,tip,key=open_journal(stack)
        admin=connect(stack,DB)
        backup=connect(stack,DB,"personal_backup")
        cert=PUB/"recipient.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
            "-subj","/CN=Disposable populated checkpoint","-keyout",PUB/"recipient.key","-out",cert],
            check=True,capture_output=True)
        (PUB/"spool").mkdir(mode=0o700)
        os.mkfifo(PUB/"dump.pipe",0o600)
        calls=0
        @contextmanager
        def snapshot(name):
            nonlocal calls
            calls+=1
            probe=health(lambda:connect_for_health(DB),journal_root=JOURNAL,key=key,tip=tip,now_ns=time.time_ns())
            check(probe["status"]=="maintenance","observer reports actual maintenance locks")
            _atomic_write(PUB,"snapshot",name.encode())
            with (PUB/"dump.pipe").open("rb") as source:
                yield source
            end=time.monotonic()+30
            while not (PUB/"exported").is_file() and time.monotonic()<end:
                time.sleep(0.1)
            check((PUB/"exported").is_file(),"exact pg_dump completion")
        adapter=ParkedPostgres(backup,PARK,snapshot)
        now=datetime.now(IST)
        # Model the 03:30 boundary without changing either host clock.
        settings=dict(now=now.replace(hour=3,minute=30),clock=day_time(3,30),spool=PUB/"spool",
                      certificate=cert,certificate_sha256=sha256(cert.read_bytes()).hexdigest())
        artifact=daily(journal,adapter,**settings)
        check(daily(journal,adapter,**settings)==artifact and calls==1,"one daily checkpoint at IST boundary")
        _,entry=journal.operation(_identity(journal.head,now.date())[0])
        check(tip.read()==journal.head and entry["evidence"]["ciphertext_sha256"]==artifact.removesuffix(".cms"),
              "checkpoint ciphertext and trusted journal binding")
        cluster,=admin.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()
        _atomic_write(PUB,"checkpoint",canonical(dict(artifact=artifact, day=now.date().isoformat(),
                epoch=journal.head["authority_epoch"], database_head=entry["evidence"]["database_head_sha256"],
                checkpoint_sha256=sha256(record_bytes(entry)).hexdigest(),origin=cluster)))
    with ExitStack() as stack:
        backup=connect(stack,DB,"personal_backup")
        tip=FileHeadCustody(TIP)
        scrub_parked(ParkedPostgres(backup,PARK,None),JOURNAL,key,tip)
    print("PASS 03:30 IST fixture maintenance, read-only observer, native consistent export, idempotent checkpoint and full scrub")


def restored():
    from datetime import date
    from dincharya.checkpoint_pg import PG_HEAD,bind_checkpoint_history
    from dincharya.checkpoint_review import RestoreReviews,verified_retention
    proof=json.loads((PUB/"checkpoint").read_bytes())
    with ExitStack() as stack:
        admin=connect(stack,"dincharya_recovery_fixture_receipt")
        journal,tip,_=open_journal(stack)
        check(admin.execute("SELECT enabled FROM beta.authority").fetchone()==(False,), "restore remains disabled")
        check(admin.execute("SELECT prior_epoch::text FROM beta.recovery_epoch_fence").fetchone()==(proof["epoch"],),"restore renewed epoch")
        query=PG_HEAD.replace("a.epoch::text,", "%s::text,").replace("'epoch',a.epoch,'enabled',a.enabled", "'epoch',%s::uuid,'enabled',true")
        _,head=admin.execute(query,(proof["epoch"],proof["epoch"])).fetchone()
        check(bind_checkpoint_history(admin,head)==proof["database_head"],"restore exact bound operation, abort and release history")
        cluster,=admin.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()
        check(cluster!=proof["origin"],"independent restore cluster")
        spool=PUB/"spool"
        day=date.fromisoformat(proof["day"])
        digest=proof["artifact"].removesuffix(".cms")
        review=PUB/"review"
        review.mkdir(mode=0o700)
        signed=canonical(dict(version=1,day=proof["day"],ciphertext_sha256=digest,checkpoint_sha256=proof["checkpoint_sha256"],
                              database_head_sha256=proof["database_head"],epoch=proof["epoch"],restore_fenced=True,
                              origin_cluster=proof["origin"],restore_cluster=cluster))
        _atomic_write(review,digest+".json",signed)
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            keyfile=os.path.join(folder,"signer.pem")
            public=review/"reviewer.pem"
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",keyfile],check=True,capture_output=True)
            subprocess.run(["openssl","pkey","-in",keyfile,"-pubout","-out",public],check=True,capture_output=True)
            public.chmod(0o600)
            signature=review/(digest+".sig")
            subprocess.run(["openssl","pkeyutl","-sign","-inkey",keyfile,"-rawin","-in",review/(digest+".json"),
                            "-out",signature],check=True,capture_output=True)
            signature.chmod(0o600)
        retention=verified_retention(journal,spool,[day],RestoreReviews(review,sha256(public.read_bytes()).hexdigest()))
        check(retention.daily==retention.weekly==(proof["artifact"],) and not retention.surplus,"restored ciphertext eligible")
    print("PASS populated encrypted restore, exact checkpoint history, retained abort, fenced target, one retention-eligible artifact")
