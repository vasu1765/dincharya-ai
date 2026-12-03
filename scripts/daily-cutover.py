"""Local attended cutover provisioning. Standard output contains only requested plan bytes."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import UUID
import sys

from dincharya.authority_journal import _atomic_write, _open_file, canonical
from dincharya.operational_custody import FileHeadCustody, private_bytes, private_root
from dincharya.planned_cutover import PlannedCutover, plan_bytes
from dincharya.daily_checkpoint import _stopped
from dincharya.segmented_journal import SegmentedJournal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("genesis","plan","prepare","commit","finish","cancel"))
    parser.add_argument("--state",type=Path,required=True)
    parser.add_argument("--custody",type=Path,required=True)
    parser.add_argument("--journal",type=Path,required=True)
    parser.add_argument("--tip",type=Path,required=True)
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--socket",required=True)
    parser.add_argument("--port",type=int,default=5432)
    parser.add_argument("--revision",required=True)
    parser.add_argument("--host",required=True)
    parser.add_argument("--epoch")
    parser.add_argument("--archive-sha")
    parser.add_argument("--expires",type=int)
    parser.add_argument("--plan-sha")
    parser.add_argument("--operation")
    args=parser.parse_args()
    HOST = "44c1ef83-c50e-4ecc-8f19-4b112bc40f29"
    if args.host!=HOST or not (args.socket.startswith("/") or args.socket=="db"):
        raise ValueError("Reviewed Acer target required")
    roots=[private_root(p) for p in (args.state,args.custody,args.tip,args.archive)]
    _stopped(roots[0])
    if args.journal.parent not in {p.parent for p in roots} or any(
        a.is_relative_to(b) or b.is_relative_to(a) for i,a in enumerate(roots+[args.journal]) for b in (roots+[args.journal])[:i]
    ):
        raise ValueError("Separate protected custody roots required")
    key=private_bytes(roots[1],"journal.key",32)
    if len(key)!=32:
        raise ValueError("Invalid journal key size")
    if args.action=="genesis":
        if not args.epoch or str(UUID(args.epoch))!=args.epoch or not UUID(args.epoch).int:
            raise ValueError("Exact database epoch required")
        if args.journal.exists() or args.journal.is_symlink() or any(roots[2].iterdir()):
            raise ValueError("Genesis requires an unused journal and empty tip")
        with SegmentedJournal.create(args.journal,key,authority_epoch=args.epoch) as journal:
            if not args.epoch or journal.head["authority_epoch"]!=args.epoch:
                raise ValueError("Exact database epoch required")
            os.close(_open_file(roots[2],"custody.lock",os.O_WRONLY|os.O_CREAT|os.O_EXCL))
            _atomic_write(roots[2],"head.json",canonical(journal.head))
        return
    import psycopg
    role="personal_cutover_executor" if args.action=="commit" else "personal_cutover_reviewer"
    key_file=private_bytes(roots[1],role+".key",1024).decode().strip()
    if not key_file or any(c.isspace() for c in key_file) or any(k.startswith("PG") for k in os.environ):
        raise ValueError("Explicit protected database credentials required")
    tip=FileHeadCustody(roots[2])
    with (SegmentedJournal.open(args.journal,key,trusted_head=tip.read()) as journal,
          psycopg.connect(host=args.socket,port=args.port,dbname="dincharya_personal_candidate",
                          user=role,password=key_file,autocommit=True,connect_timeout=3,
                          options="-c statement_timeout=30000 -c lock_timeout=3000") as connection):
        journal.bind_tip_custodian(tip)
        approval=private_bytes(roots[1],"next-approval.json",65536)
        proof=private_bytes(roots[1],"restore-review.json",8192)
        if args.action=="plan":
            baseline,=connection.execute("SELECT beta.cutover_baseline()").fetchone()
            if journal.head["authority_epoch"]!=baseline["epoch"]:
                raise ValueError("Journal epoch differs from database")
            sys.stdout.buffer.write(plan_bytes(baseline,approval,args.revision,args.host,args.archive_sha,proof,args.expires))
            return
        raw=private_bytes(roots[1],"cutover-plan.json",65536)
        plan=json.loads(raw)
        if (plan["approval_sha256"],plan["revision"])!=(sha256(approval).hexdigest(),args.revision):
            raise ValueError("Plan and approval do not match")
        plan_bytes(plan["baseline"],approval,args.revision,args.host,plan["archive_sha256"],proof,plan["expires"],
                   clock=lambda:plan["expires"]-1)
        transition=PlannedCutover(journal,*[roots[i] for i in (0,3)],raw,args.plan_sha,args.operation,proof)
        getattr(transition,args.action)(connection)


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print("Cutover stopped",type(error).__name__,getattr(error,"sqlstate",None) or "",file=sys.stderr)
        raise SystemExit(1)
