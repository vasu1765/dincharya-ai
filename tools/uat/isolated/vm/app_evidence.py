"""Independent read-only application evidence inside the disposable guest."""

from hashlib import sha256
import time

from dincharya.authority_journal import AuthorityJournal, record_bytes

from ..telegram import receipts
from . import require

ROUTE_SQL = """SELECT jsonb_build_object(
    'conflict_router', to_regprocedure('beta.ui_override_disclosure(bigint,bigint,uuid)') IS NOT NULL,
    'gregorian', to_regprocedure('beta.ui_gregorian_spec(bigint,bigint,uuid)') IS NOT NULL
)"""
READS = {"snapshot": receipts.SNAPSHOT_SQL, "routes": ROUTE_SQL}


class AppEvidence:
    """Use a separate, provisioned Unix-socket login and an independently held tip."""

    def __init__(self, conn, *, database_id, login, socket_dir, custody, transport_facts, monotonic=time.monotonic):
        require(conn.autocommit and conn.info.user == login and conn.info.host == socket_dir
                and socket_dir.startswith("/") and conn.info.dbname == "dincharya_personal_candidate",
                "independent disposable socket login required")
        self.conn, self.database_id, self.login = conn, database_id, login
        self.custody, self.transport_facts, self.monotonic = custody, transport_facts, monotonic

    def _budget(self, deadline):
        ms = int((deadline - self.monotonic()) * 1000)
        if ms <= 0:
            raise TimeoutError
        return str(ms)

    def read(self, statement, deadline):
        require(statement in READS, "unreviewed evidence statement")
        self._budget(deadline)
        with self.conn.transaction():
            self.conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            self.conn.execute("SELECT set_config('statement_timeout', %s, true)", (self._budget(deadline),))
            ident = self.conn.execute(
                "SELECT system_identifier::text, current_user::text, current_setting('transaction_read_only') "
                "FROM pg_control_system()"
            ).fetchone()
            require(ident == (self.database_id, self.login, "on"), "evidence database boundary differs")
            self.conn.execute("SELECT set_config('statement_timeout', %s, true)", (self._budget(deadline),))
            result, = self.conn.execute(READS[statement]).fetchone()
        if statement == "snapshot":
            snapshot = receipts.parse_snapshot(result)
            with self.custody(deadline) as (journal_dir, verifier_key, independently_stored_tip):
                proof = AuthorityJournal.read(journal_dir, verifier_key, trusted_head=independently_stored_tip)
                check_journal(snapshot, proof)
        self._budget(deadline)
        return result

    def status(self, deadline):
        self._budget(deadline)
        return self.transport_facts(deadline)


def check_journal(snapshot, verification):
    """Join SQL markers to authenticated journal bytes, without exporting the records."""
    require(verification.history_status == "trusted_tip_match", "journal lacks an independent exact tip")
    by_op = {}
    for record in verification.records:
        by_op.setdefault(record["operation_id"], {})[record["phase"]] = record

    def intent(row):
        phases = by_op.get(row["operation"], {})
        record = phases.get("intent")
        require(record is not None and row.get("intent_sha256") == sha256(record_bytes(record)).hexdigest(),
                "SQL marker names a different journal intent")
        return phases

    for marker in snapshot["journal_operation"]:
        phases = intent(marker)
        require(phases["intent"]["event"] == marker["event"] and "commit" in phases,
                "SQL decision lacks its authenticated commit")
    for reservation in snapshot["delivery_reservation"]:
        phases = intent(reservation)
        obj = phases["intent"]["object"]
        require(phases["intent"]["event"] == "reminder" and obj["rule_id"] == reservation["rule"]
                and obj["attempt_lease"] == reservation["lease"] and obj["attempt_number"] == reservation["attempt"]
                and obj["offset_minutes"] == reservation["minutes"]
                and receipts._instant(obj["occurrence_start"]) == receipts._instant(reservation["starts"]),
                "SQL reservation differs from its journaled lease")
    for outcome in snapshot["delivery_outcome"]:
        record = by_op.get(outcome["operation"], {}).get("outcome")
        require(record is not None and record["event"] == "reminder"
                and record["evidence"]["outcome"] == outcome["outcome"]
                and record["evidence"]["receipt_sha256"] == outcome["receipt_sha256"],
                "SQL delivery outcome differs from its authenticated receipt digest")
