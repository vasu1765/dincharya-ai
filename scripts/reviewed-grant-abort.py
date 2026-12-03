"""Resolve one reviewed failed lunar grant while the operator is parked."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from dincharya.authority_journal import InvalidTransition, _open_file, canonical, record_bytes
from dincharya.daily_checkpoint import _stopped
from dincharya.journal_operations import JournalOperations
from dincharya.operational_custody import FileHeadCustody, private_bytes, private_root
from dincharya.segmented_journal import SegmentedJournal


def execute(args):
    import psycopg

    root,custody=private_root(args.state),private_root(args.custody)
    _stopped(root)
    raw=private_bytes(custody,"grant-abort-review.json",8192)
    review=json.loads(raw)
    if canonical(review)!=raw or sha256(raw).hexdigest()!=args.review_sha or set(review)!={
        "operation","intent_sha256","expected_tip_sha256","epoch","stream",
    }:
        raise InvalidTransition("Exact owner-reviewed grant-abort record required")
    if any(name.startswith("PG") for name in os.environ):
        raise InvalidTransition("Use the scoped passfiles")
    key=private_bytes(custody,"journal.key",32)
    tip=FileHeadCustody(args.tip)
    with ExitStack() as stack:
        journal=stack.enter_context(SegmentedJournal.open(args.journal,key,trusted_head=tip.read()))
        journal.bind_tip_custodian(tip)
        first,last=journal.operation(review["operation"])
        if (sha256(record_bytes(first)).hexdigest()!=review["intent_sha256"]
                or journal.head["stream_id"]!=review["stream"] or first["authority_epoch"]!=review["epoch"]
                or (journal.head["record_digest"]!=review["expected_tip_sha256"]
                    and not (last["phase"] in ("abort","commit")
                        and last["previous_digest"]==review["expected_tip_sha256"]
                        and sha256(record_bytes(last)).hexdigest()==journal.head["record_digest"]))):
            raise InvalidTransition("Authenticated history differs from the owner review")
        def connect(role):
            name=role+".pgpass"
            os.close(_open_file(custody,name,os.O_RDONLY))
            return stack.enter_context(psycopg.connect(
                host="db",dbname="dincharya_personal_candidate",user=role,
                passfile=str(custody/name),autocommit=True,connect_timeout=3,
                options="-c statement_timeout=15000 -c lock_timeout=4000"))
        attestor=connect("personal_journal_attestor")
        operator=connect("personal_operator")
        return JournalOperations(journal,attestor,operator).resolve_failed_grant(review["operation"],args.review_sha,root)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for option in ("state","custody","journal","tip"):
        parser.add_argument("--"+option,required=True,type=Path)
    parser.add_argument("--review-sha",required=True)
    try:
        print("PASS exact lunar grant outcome:",execute(parser.parse_args()))
    except Exception as error:
        print("Grant resolution stopped",type(error).__name__,getattr(error,"sqlstate",None) or "",file=sys.stderr)
        raise SystemExit(1)
