"""Attended cutover. Redirect baseline and plan outputs to owner-only files."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from uuid import UUID

from dincharya.authority_journal import _atomic_write, _open_file, canonical
from dincharya.journal_replacement import PreActivationReplacement
from dincharya.operational_custody import FileHeadCustody, private_bytes, private_root
from dincharya.planned_cutover import PlannedCutover, plan_bytes
from dincharya.daily_checkpoint import _stopped
from dincharya.segmented_journal import SegmentedJournal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("baseline","genesis","plan","prepare","prepare-replacement","commit","finish","cancel"))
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
    parser.add_argument("--replacement-sha")
    parser.add_argument("--stream")
    args=parser.parse_args()
    HOST = "44c1ef83-c50e-4ecc-8f19-4b112bc40f29"
    if args.host!=HOST or not (args.socket.startswith("/") or args.socket=="db"):
        raise ValueError("Reviewed Acer target required")
    roots=[private_root(p) for p in (args.state,args.custody,args.tip,args.archive)]
    _stopped(roots[0])
    if not args.journal.is_absolute() or args.journal.resolve()!=args.journal or any(
        a.is_relative_to(b) or b.is_relative_to(a) for i,a in enumerate(roots+[args.journal]) for b in (roots+[args.journal])[:i]
    ):
        raise ValueError("Separate protected custody roots required")
    if args.action=="genesis":
        key=private_bytes(roots[1],"journal.key",32)
        if len(key)!=32:
            raise ValueError("Invalid journal key size")
        if not args.epoch or str(UUID(args.epoch))!=args.epoch or not UUID(args.epoch).int:
            raise ValueError("Exact database epoch required")
        if args.journal.exists() or args.journal.is_symlink() or any(roots[2].iterdir()):
            raise ValueError("Genesis requires an unused journal and empty tip")
        with SegmentedJournal.create(args.journal,key,authority_epoch=args.epoch,stream_id=args.stream) as journal:
            os.close(_open_file(roots[2],"custody.lock",os.O_WRONLY|os.O_CREAT|os.O_EXCL))
            _atomic_write(roots[2],"head.json",canonical(journal.head))
        return
    import psycopg
    role="personal_cutover_executor" if args.action=="commit" else "personal_cutover_reviewer"
    if any(k.startswith("PG") for k in os.environ):
        raise ValueError("Explicit protected database credentials required")
    passfile=role+".pgpass"
    os.close(_open_file(roots[1],passfile,os.O_RDONLY))
    settings=dict(host=args.socket,port=args.port,dbname="dincharya_personal_candidate",
                  user=role,passfile=str(roots[1]/passfile),autocommit=True,connect_timeout=3,
                  options="-c statement_timeout=30000 -c lock_timeout=3000")
    if args.action=="baseline":
        with psycopg.connect(**settings) as connection:
            baseline,=connection.execute("SELECT beta.cutover_baseline()").fetchone()
            sys.stdout.buffer.write(canonical(baseline))
        return
    key=private_bytes(roots[1],"journal.key",32)
    if len(key)!=32:
        raise ValueError("Invalid journal key size")
    tip=FileHeadCustody(roots[2])
    with (SegmentedJournal.open(args.journal,key,trusted_head=tip.read()) as journal,
          psycopg.connect(**settings) as connection):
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
        transition=PlannedCutover(journal,roots[0],roots[3],raw,args.plan_sha,args.operation,proof)
        if args.action=="prepare-replacement":
            incident=private_bytes(roots[1],"replacement-review.json",8192)
            PreActivationReplacement(transition,incident,args.replacement_sha).prepare(connection)
        else:
            getattr(transition,args.action)(connection)


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print("Cutover stopped",type(error).__name__,getattr(error,"sqlstate",None) or "",file=sys.stderr)
        raise SystemExit(1)
