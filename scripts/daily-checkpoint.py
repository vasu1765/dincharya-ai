"""Journal-bound daily checkpoint (OPS-03): checkpoint_pg.daily through the reviewed parked adapter.

Requires STOP to be present and the operator parked. Host-side wiring only: reads the journal key from the
existing journal custody, connects as personal_backup with a libpq passfile (no password in argv or environment)
and a pinned PG17 pg_dump. Idempotent per IST day. Natively exercised only by tests/native_calendar_publication.py;
a native run of this entry point needs owner authorization.
"""
from datetime import datetime
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dincharya import ops_maintenance as ops  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    cfg = ops.load_config(parser.parse_args(argv).config)
    from contextlib import ExitStack, contextmanager
    import psycopg
    from dincharya.checkpoint_pg import ParkedPostgres, PgDump17, daily
    from dincharya.daily_checkpoint import IST
    from dincharya.operational_custody import FileHeadCustody, private_bytes, private_root
    from dincharya.segmented_journal import SegmentedJournal

    @contextmanager
    def open_journal():
        with ExitStack() as stack:
            tip = FileHeadCustody(cfg.path("TIP"))
            key = private_bytes(private_root(cfg.path("JOURNAL_CUSTODY")), "journal.key", 32)
            journal = stack.enter_context(SegmentedJournal.open(private_root(cfg.path("JOURNAL")), key, trusted_head=tip.read()))
            journal.bind_tip_custodian(tip)
            yield journal

    def connect():
        return psycopg.connect(host=cfg["PGDUMP_HOST"], port=cfg.int("PGDUMP_PORT"), dbname="dincharya_personal_candidate",
                               user="personal_backup", passfile=cfg["PGDUMP_PASSFILE"], autocommit=True, connect_timeout=5)

    name = ops.run_checkpoint(cfg, open_journal=open_journal, connect=connect, daily=daily, adapter_type=ParkedPostgres,
                              dump_type=PgDump17, now=datetime.now(IST))
    print("checkpoint not yet due" if name is None else "checkpoint sealed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit("Checkpoint stopped: " + type(exc).__name__) from None
