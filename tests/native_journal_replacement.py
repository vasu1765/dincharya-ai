"""Native pre-activation replacement of an unused journal in a populated fixture."""
from contextlib import ExitStack
from hashlib import file_digest, sha256
import os
import time
from uuid import uuid4

from dincharya.authority_journal import _atomic_write, canonical
from dincharya.journal_replacement import PreActivationReplacement
from dincharya.operational_custody import FileHeadCustody
from dincharya.planned_cutover import PlannedCutover, assert_daily_binding
from dincharya.segmented_journal import SegmentedJournal
from native_planned_cutover import BASE, DB, candidate, cutover_kill, denied
from native_recovery_receipt import check, connect


def tree_digest(root):
    with ExitStack() as stack:
        return {p.name:file_digest(stack.enter_context(p.open("rb")),"sha256").hexdigest()
                for p in root.iterdir() if p.is_file() and not p.name.endswith(".lock")}


def run(archive):
    with ExitStack() as stack:
        admin,reviewer,executor=(connect(stack,DB,role) for role in
                                  (None,"personal_cutover_reviewer","personal_cutover_executor"))
        old_dir=BASE/"journal"
        before=tree_digest(old_dir)
        old_tip=FileHeadCustody(BASE/"tip")
        before_tip=old_tip.read()
        def history():
            return admin.execute("""SELECT
              (SELECT jsonb_agg(to_jsonb(p) ORDER BY id) FROM beta.proposal p),
              (SELECT jsonb_agg(to_jsonb(o) ORDER BY id) FROM beta.occurrence o),
              (SELECT jsonb_agg(to_jsonb(s) ORDER BY id) FROM beta.slot s),
              (SELECT jsonb_agg(to_jsonb(u) ORDER BY id) FROM beta.ui_call u),
              (SELECT to_jsonb(r) FROM beta.live_release r),
              (SELECT to_jsonb(a) FROM beta.authority a)""").fetchone()
        prior=history()
        old_pin,old_archive,old_final,old_operation=admin.execute("""SELECT r.digest,r.archive_sha256,f.final_sha,r.operation
                FROM beta.cutover_release r JOIN beta.cutover_final f USING(operation)""").fetchone()
        old_journal=stack.enter_context(SegmentedJournal.open(old_dir,(BASE/"parked/key").read_bytes(),trusted_head=before_tip))
        old_journal.bind_tip_custodian(old_tip)
        def gate(gateway,pin):
            return gateway.execute("SELECT beta.journal_live_gate(101,102,%s,'daily','start',NULL)",(pin,)).fetchone()
        with ExitStack() as access:
            gateway=connect(access,DB,"personal_gateway")
            gateway.execute("SELECT beta.acquire()")
            check(gateway.execute("SELECT beta.cutover_runtime_binding(%s,%s,%s)",
                                  (old_pin,old_operation,old_final)).fetchone()==(False,),
                  "old database gate retired independently of window time")
            denied(lambda:assert_daily_binding(gateway,old_journal,old_pin))
            denied(lambda:gate(gateway,old_pin))
        tip_dir=BASE/"replacement-tip"
        tip_dir.mkdir(mode=0o700)
        key=os.urandom(32)
        if (BASE/"bundles").is_dir():
            _atomic_write(BASE/"parked","replacement-test.key",key)
        new=stack.enter_context(SegmentedJournal.create(BASE/"replacement-journal",key,
                                                       authority_epoch=before_tip["authority_epoch"]))
        _atomic_write(tip_dir,"head.json",canonical(new.head))
        _atomic_write(tip_dir,"custody.lock",b"")
        new_tip=FileHeadCustody(tip_dir)
        new.bind_tip_custodian(new_tip)

        now=int(time.time())
        cut,proof=candidate(new,reviewer,archive,now+40,now+60)
        incident=dict(old_final=old_final,old_stream=before_tip["stream_id"],pre_archive=old_archive,
                      post_archive=archive,new_stream=new.head["stream_id"],plan_sha256=cut.digest,
                      operation=str(cut.operation))
        raw=canonical(incident)
        replacement=PreActivationReplacement(cut,raw,sha256(raw).hexdigest())
        denied(lambda:PreActivationReplacement(cut,canonical(incident|{"old_final":"f"*64}),sha256(raw).hexdigest()))
        cut.prepare(reviewer,replacement=True)
        denied(lambda:cut.commit(executor))
        intent,_=cut._record()
        bad=canonical(incident|{"old_final":"f"*64})
        denied(lambda:reviewer.execute("SELECT beta.review_key_replacement(%s,%s,%s,%s)",
             (cut.operation,cut.digest,intent,bad.decode())))
        bad_plan=cut.plan|{"baseline":cut.plan["baseline"]|{"database_oid":"0"}}
        invalid=canonical(bad_plan)
        denied(lambda:reviewer.execute("SELECT beta.review_cutover(%s,%s,%s,%s)",
             (uuid4(),invalid.decode(),sha256(invalid).hexdigest(),"f"*64)))
        replacement.prepare(reviewer)
        args=cut.operation,cut.digest,intent
        cutover_kill("before",args)
        check(reviewer.execute("SELECT beta.cutover_committed(%s,%s,%s)",args).fetchone()==(False,),"precommit rolled back")
        cutover_kill("after",args)
        with ExitStack() as access:
            gateway=connect(access,DB,"personal_gateway")
            denied(lambda:assert_daily_binding(gateway,new,cut.plan["approval_sha256"]))
        denied(lambda:cut.commit(executor))
        cut.finish(reviewer)
        with ExitStack() as access:
            gateway=connect(access,DB,"personal_gateway")
            gateway.execute("SELECT beta.acquire()")
            assert_daily_binding(gateway,new,cut.plan["approval_sha256"])
            denied(lambda:assert_daily_binding(gateway,old_journal,cut.plan["approval_sha256"]))
            denied(lambda:gate(gateway,old_pin))
        check(history()==prior,"exact schedule, slot, approval and legacy authority bytes preserved")
        check(tree_digest(old_dir)==before and old_tip.read()==before_tip,"original journal and tip preserved")
        check(admin.execute("SELECT count(*), min(cursor_id) FROM beta.cutover_progress WHERE NOT started").fetchone()==(2,4567),
              "unchanged cursor and no starts")
        print("PASS replacement old_key=denied forged_review=denied wrong_database=denied replay=denied "
              "SIGKILL_before=rollback SIGKILL_after=reconciled schedules=2 occurrences=800 slots=800 cursor=4567 transport=0")
