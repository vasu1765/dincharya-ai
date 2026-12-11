"""Journal-bound daily checkpoint (OPS-03): checkpoint_pg.daily through the reviewed parked adapter.

Run with PYTHONPATH set to the verified RELEASE checkout so every ``dincharya.*`` import is the reviewed release code;
this script lives in the tooling tree and deliberately imports nothing from it. It takes only paths and digests (no
secrets): the journal key is read from journal custody and the database login uses a libpq passfile. STOP must exist.
Prints ``checkpoint sealed`` or ``checkpoint deferred`` (before the IST gate: NOT a completed checkpoint).
Known gap: the connection endpoint is not cryptographically bound to the pinned database container; see
docs/OPS_MAINTENANCE.md. Keep CHECKPOINT=skip until the owner approves a native run.
"""
from datetime import datetime, time as dtime
from pathlib import Path
import argparse


def run(args, *, open_journal, connect, daily, adapter_type, dump_type, now):
    hour, minute = args.clock.split(":")
    with open_journal() as journal, connect() as connection:
        dump = dump_type(Path(args.pgdump), args.pgdump_sha256, Path(args.passfile), args.host, args.port)
        adapter = adapter_type(connection, Path(args.operator_root), dump)
        return daily(journal, adapter, now=now, clock=dtime(int(hour), int(minute)), spool=Path(args.spool),
                     certificate=Path(args.cert), certificate_sha256=args.cert_sha256)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("operator-root", "journal", "tip", "journal-custody", "spool", "cert", "cert-sha256", "clock", "pgdump",
                 "pgdump-sha256", "passfile", "host"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--port", type=int, required=True)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    from contextlib import ExitStack, contextmanager
    import psycopg
    from dincharya.checkpoint_pg import ParkedPostgres, PgDump17, daily
    from dincharya.daily_checkpoint import IST
    from dincharya.operational_custody import FileHeadCustody, private_bytes, private_root
    from dincharya.segmented_journal import SegmentedJournal

    @contextmanager
    def open_journal():
        with ExitStack() as stack:
            tip = FileHeadCustody(Path(args.tip))
            key = private_bytes(private_root(args.journal_custody), "journal.key", 32)
            journal = stack.enter_context(SegmentedJournal.open(private_root(args.journal), key, trusted_head=tip.read()))
            journal.bind_tip_custodian(tip)
            yield journal

    def connect():
        return psycopg.connect(host=args.host, port=args.port, dbname="dincharya_personal_candidate", user="personal_backup",
                               passfile=args.passfile, autocommit=True, connect_timeout=5)

    name = run(args, open_journal=open_journal, connect=connect, daily=daily, adapter_type=ParkedPostgres,
               dump_type=PgDump17, now=datetime.now(IST))
    print("checkpoint deferred" if name is None else "checkpoint sealed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit("Checkpoint stopped: " + type(exc).__name__) from None
