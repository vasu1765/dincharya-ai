"""Only the networkless PG17 checkpoint mode may use this synthetic fixture."""
from contextlib import contextmanager, ExitStack
from datetime import date, datetime, time
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tempfile
import time as wall
from unittest.mock import Mock

from dincharya.authority_journal import InvalidTransition, _atomic_write, _read_json, canonical, record_bytes
from dincharya.checkpoint_pg import ParkedPostgres, PG_HEAD, daily, health
from dincharya.checkpoint_review import RestoreReviews, verified_retention
from dincharya.daily_checkpoint import IST, _identity
from dincharya.operational_custody import FileHeadCustody
from dincharya.segmented_journal import SegmentedJournal
from psycopg import sql

from native_recovery_receipt import STATE, FRESH, check, connect, denied, role_proof


DB="dincharya_personal_candidate"
OPS=("personal_backup","personal_observer")


def provision(_):
    check(FRESH,"disposable operation mode")
    with ExitStack() as stack:
        admin=connect(stack,DB)
        for role in OPS:
            check(admin.execute("SELECT rolcanlogin,rolsuper FROM pg_roles WHERE rolname=%s",(role,)).fetchone()==(False,False),
                  "fresh operation role")
            admin.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(role_proof(role))))
        observer=connect(stack,DB,"personal_observer")
        backup=connect(stack,DB,"personal_backup")
        denied(lambda:observer.execute("SELECT * FROM beta.authority"))
        denied(lambda:backup.execute("UPDATE beta.authority SET enabled=false"))
    print("PASS independent_backup_and_observer_roles=2 scoped_denials=2")


def checkpoint(_):
    check(FRESH,"disposable checkpoint mode")
    for name in ("state","spool","tip"):
        (STATE/name).mkdir(mode=0o700,parents=True)
    _atomic_write(STATE/"state","STOP",b"")
    _atomic_write(STATE/"tip","custody.lock",b"")
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=Disposable checkpoint",
                    "-keyout",STATE/"recipient.key","-out",STATE/"recipient.pem"],check=True,capture_output=True)
    certificate=STATE/"recipient.pem"
    certificate_sha=sha256(certificate.read_bytes()).hexdigest()
    os.mkfifo(STATE/"dump.pipe",mode=0o600)
    key=os.urandom(32)
    now=datetime.now(IST)
    with ExitStack() as stack:
        admin=connect(stack,DB)
        backup=connect(stack,DB,"personal_backup")
        role=connect(stack,DB,"personal_gateway")
        epoch,dbhead=admin.execute(PG_HEAD).fetchone()
        journal=stack.enter_context(SegmentedJournal.create(STATE/"journal",key,authority_epoch=epoch))
        _atomic_write(STATE/"tip","head.json",canonical(journal.head))
        witness=FileHeadCustody(STATE/"tip")
        journal.bind_tip_custodian(witness)
        settings=dict(now=now,clock=time(0),spool=STATE/"spool",certificate=certificate,certificate_sha256=certificate_sha)
        check(role.execute("SELECT beta.acquire()").fetchone()==(True,),"gateway owns lock during negative probe")
        trap=Mock(side_effect=AssertionError("open dump before maintenance fence"))
        try:
            daily(journal,ParkedPostgres(backup,STATE/"state",trap),**settings)
        except InvalidTransition:
            trap.assert_not_called()
        else:
            raise AssertionError("backup crossed gateway lock")
        role.close()

        @contextmanager
        def failed(_snapshot):
            with tempfile.TemporaryFile() as stream:
                stream.write(b"partial synthetic stream")
                stream.seek(0)
                yield stream
            raise InvalidTransition("synthetic interrupted backup")

        try:
            daily(journal,ParkedPostgres(backup,STATE/"state",failed),**settings)
        except InvalidTransition:
            check(journal.head["sequence"]==0,"interrupted backup left no checkpoint")
        else:
            raise AssertionError("incomplete backup became eligible")

        attempts=0
        @contextmanager
        def actual(snapshot):
            nonlocal attempts
            attempts+=1
            sample=health(lambda:connect_for_health(DB),journal_root=STATE/"journal",key=key,tip=witness,now_ns=wall.time_ns())
            check(sample["status"]=="maintenance","observer distinguishes the backup locks from active service")
            _atomic_write(STATE,"snapshot",snapshot.encode("ascii"))
            with (STATE/"dump.pipe").open("rb") as stream:
                yield stream
            end=wall.monotonic()+20
            while not (STATE/"stream-success").is_file() and wall.monotonic()<end:
                wall.sleep(0.1)
            if not (STATE/"stream-success").is_file():
                raise InvalidTransition("disposable pg_dump did not complete")

        adapter=ParkedPostgres(backup,STATE/"state",actual)
        artifact=daily(journal,adapter,**settings)
        check(daily(journal,adapter,**settings)==artifact and attempts==1,"one native export for this IST checkpoint date")
        check(witness.read()==journal.head and journal.head["sequence"]==1,"independently pinned checkpoint")
        operation,_=_identity(journal.head,now.date())
        _,record=journal.operation(operation)
        check(record["evidence"]==dict(database_head_sha256=dbhead,ciphertext_sha256=artifact.removesuffix(".cms")),
              "pinned ciphertext and exact database head")
        probe=health(lambda:connect_for_health(DB),journal_root=STATE/"journal",key=key,tip=witness,now_ns=wall.time_ns())
        check(probe["status"]=="available" and not probe["poller"] and not probe["worker"],"parked aggregate monitor")
        empty_reviews=Mock()
        empty_reviews.verified.return_value=False
        check(not verified_retention(journal,STATE/"spool",[now.date()],empty_reviews).daily,
              "unrestored ciphertext excluded from retention")
        _atomic_write(STATE,"synthetic-journal.key",key)
        origin,=admin.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()
        _atomic_write(STATE,"captured",canonical(dict(epoch=epoch,database_head=dbhead,artifact=artifact,
                      captured_day=now.date().isoformat(),origin_cluster=origin)))
    print("PASS maintenance_lock_denial=1 interrupted_checkpoints=0 pg_dumps=1 checkpoints=1 health=parked maintenance_classified=1 retention_unreviewed=0")


@contextmanager
def connect_for_health(database):
    with ExitStack() as stack:
        yield connect(stack,database,"personal_observer")


def restored(_):
    check(FRESH,"disposable restore mode")
    fixture=_read_json(STATE,"captured")
    with ExitStack() as stack:
        admin=connect(stack,"dincharya_recovery_fixture_receipt")
        check(admin.execute("SELECT enabled,epoch::text FROM beta.authority").fetchone()[0] is False,
              "restored snapshot stays disabled")
        check(admin.execute("SELECT prior_epoch::text FROM beta.recovery_epoch_fence").fetchone()==(fixture["epoch"],),
              "restored exact old epoch and fenced")
        statements=PG_HEAD.replace("a.epoch::text,", "%s::text,").replace("'epoch',a.epoch,'enabled',a.enabled", "'epoch',%s::uuid,'enabled',true")
        check(admin.execute(statements,(fixture["epoch"],fixture["epoch"])).fetchone()==(fixture["epoch"],fixture["database_head"]),
              "restored copy matches checkpoint operation history")
        check(admin.execute("SELECT count(*) FROM beta.slot WHERE state='cancelled'").fetchone()==(2,),"archived reminder rows restored and fenced")
        cluster,=admin.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()
        check(cluster!=fixture["origin_cluster"],"independent restore cluster")
        review=STATE/"independent-review"
        review.mkdir(mode=0o700)
        day=date.fromisoformat(fixture["captured_day"])
        digest=fixture["artifact"].removesuffix(".cms")
        tip=FileHeadCustody(STATE/"tip")
        journal=stack.enter_context(SegmentedJournal.open(STATE/"journal",(STATE/"synthetic-journal.key").read_bytes(),trusted_head=tip.read()))
        journal.bind_tip_custodian(tip)
        _,record=journal.operation(_identity(journal.head,day)[0])
        signed=canonical(dict(version=1,day=day.isoformat(),ciphertext_sha256=digest,
                         checkpoint_sha256=sha256(record_bytes(record)).hexdigest(),database_head_sha256=fixture["database_head"],
                         epoch=fixture["epoch"],restore_fenced=True,origin_cluster=fixture["origin_cluster"],restore_cluster=cluster))
        _atomic_write(review,digest+".json",signed)
        with tempfile.TemporaryDirectory() as folder:
            signer=Path(folder)/"restore-signer.pem"
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",signer],check=True,capture_output=True)
            public=review/"reviewer.pem"
            subprocess.run(["openssl","pkey","-in",signer,"-pubout","-out",public],check=True,capture_output=True)
            public.chmod(0o600)
            signature=review/(digest+".sig")
            subprocess.run(["openssl","pkeyutl","-sign","-inkey",signer,"-rawin","-in",review/(digest+".json"),
                            "-out",signature],check=True,capture_output=True)
            signature.chmod(0o600)
        reviews=RestoreReviews(review,sha256(public.read_bytes()).hexdigest())
        verified=verified_retention(journal,STATE/"spool",[day],reviews)
        check(verified.daily==verified.weekly==(fixture["artifact"],) and not verified.surplus,
              "only independently restored ciphertext can become retention-eligible")
    print("PASS second_cluster_checkpoint_restore=1 exact_history_head=1 retained_fenced_slots=2 enabled_authority=0 verified_retention=1")
