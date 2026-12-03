"""Parked PG17 snapshot and observer adapters for the attended operator."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, time
from hashlib import file_digest, sha256
from pathlib import Path
import os
import re
import subprocess

from dincharya.authority_journal import InvalidTransition, _digest, canonical
from dincharya.daily_checkpoint import IST, SnapshotState, _stopped, capture
from dincharya.journal_operations import _idle
from dincharya.operational_custody import private_root
from dincharya.segmented_journal import SCRUB_MAX_AGE_NS, SegmentedJournal, _read_manifest


_IDENTITY = "SELECT current_database(),session_user,current_user,current_setting('server_version_num')::integer"
_DATABASE = "dincharya_personal_candidate"
_LOCKS = ((943821,1),(943821,2),(18890421,))
PG_HEAD = """
SELECT a.epoch::text, encode(sha256(convert_to(jsonb_build_object('epoch',a.epoch,'enabled',a.enabled,
 'intents',(SELECT coalesce(jsonb_agg(to_jsonb(i) ORDER BY i.operation),'[]'::jsonb) FROM beta.journal_intent i),
 'outcomes',(SELECT coalesce(jsonb_agg(to_jsonb(o) ORDER BY o.operation),'[]'::jsonb) FROM beta.journal_operation o),
 'delivery',(SELECT coalesce(jsonb_agg(to_jsonb(d) ORDER BY d.operation),'[]'::jsonb) FROM beta.journal_delivery_outcome d)
 )::text,'UTF8')),'hex')
FROM beta.authority a WHERE a.singleton
"""


def _identity(connection, role):
    _idle(connection)
    row=connection.execute(_IDENTITY).fetchone()
    if row is None or row[:3]!=(_DATABASE,role,role) or row[3]//10000!=17:
        raise InvalidTransition("Unexpected PostgreSQL database, role or major version")


def bind_checkpoint_history(connection, digest):
    if connection.execute("SELECT to_regclass('beta.cutover_release') IS NOT NULL").fetchone()==(True,):
        ledger, = connection.execute("""
          SELECT jsonb_build_object(
            'releases',(SELECT jsonb_agg(to_jsonb(r) ORDER BY generation) FROM beta.cutover_release r),
            'final',(SELECT jsonb_agg(to_jsonb(f) ORDER BY operation) FROM beta.cutover_final f),
            'progress',(SELECT jsonb_agg(to_jsonb(p) ORDER BY operation) FROM beta.cutover_progress p))
        """).fetchone()
        digest = sha256(canonical({"journal_operations":digest,"release_ledger":ledger})).hexdigest()
    if connection.execute("SELECT to_regclass('beta.journal_grant_abort') IS NOT NULL").fetchone()==(True,):
        aborted, = connection.execute("""
          SELECT jsonb_agg(to_jsonb(a) ORDER BY operation) FROM beta.journal_grant_abort a
        """).fetchone()
        digest = sha256(canonical({"prior_database_head":digest,"grant_aborts":aborted})).hexdigest()
    return digest


class ParkedPostgres:
    def __init__(self, connection, state_root, dump):
        self.connection,self.state_root,self._dump=connection,private_root(state_root),dump
        self._snapshot=None

    @contextmanager
    def park(self):
        if self._snapshot is not None:
            raise InvalidTransition("Checkpoint snapshot already open")
        _stopped(self.state_root)
        _identity(self.connection,"personal_backup")
        if isinstance(self._dump,PgDump17) and (self.connection.info.host,self.connection.info.port)!=(self._dump.host,self._dump.port):
            raise InvalidTransition("Snapshot and dump must use the same PostgreSQL endpoint")
        held=[]
        try:
            for key in _LOCKS:
                predicate="SELECT pg_try_advisory_lock("+",".join("%s" for _ in key)+")"
                if self.connection.execute(predicate,key).fetchone()!=(True,):
                    raise InvalidTransition("Poller, worker or authority mutation has not drained")
                held.append(key)
            with self.connection.transaction():
                self.connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                self.connection.execute("SET LOCAL TIME ZONE 'UTC'")
                _stopped(self.state_root)
                if self.connection.execute("SELECT EXISTS(SELECT FROM beta.recovery_enable_in_progress)").fetchone()!=(False,):
                    raise InvalidTransition("Unsettled recovery activation")
                self._snapshot,=self.connection.execute("SELECT pg_export_snapshot()").fetchone()
                yield self
        finally:
            self._snapshot=None
            try:
                for key in reversed(held):
                    predicate="SELECT pg_advisory_unlock("+",".join("%s" for _ in key)+")"
                    if self.connection.execute(predicate,key).fetchone()!=(True,):
                        raise InvalidTransition("Maintenance lock state became indeterminate")
            except BaseException:
                self.connection.close()
                raise

    def observe(self):
        _stopped(self.state_root)
        if self._snapshot is None:
            raise InvalidTransition("Snapshot is not parked")
        row=self.connection.execute(PG_HEAD).fetchone()
        if row is None:
            raise InvalidTransition("Missing snapshot authority identity")
        epoch, digest = row
        return SnapshotState(epoch,bind_checkpoint_history(self.connection,digest),False,False)

    @contextmanager
    def dump(self, expected):
        if self.observe()!=expected:
            raise InvalidTransition("Snapshot changed before export")
        with self._dump(self._snapshot) as stream:
            yield stream
        if self.observe()!=expected:
            raise InvalidTransition("Snapshot changed during export")


@dataclass(frozen=True, slots=True)
class PgDump17:
    """Reviewed local executable and libpq passfile scoped to one backup login."""
    binary: Path
    binary_sha256: str
    passfile: Path
    host: str
    port: int = 5432

    @contextmanager
    def __call__(self,snapshot):
        import stat
        if (not self.binary.is_absolute() or type(self.port) is not int or not 1<=self.port<=65535
                or not (self.host.startswith("/") or self.host=="db")
                or not re.fullmatch(r"[0-9A-Fa-f-]{6,64}",snapshot)):
            raise ValueError("Unreviewed local PostgreSQL dump parameters")
        _digest(self.binary_sha256,"reviewed dump executable digest")
        if self.binary.resolve()!=self.binary:
            raise InvalidTransition("A concrete PostgreSQL dump executable is required")
        with self.binary.open("rb") as program:
            if file_digest(program,"sha256").hexdigest()!=self.binary_sha256:
                raise InvalidTransition("PostgreSQL dump executable pin mismatch")
        private_root(self.passfile.parent)
        info=self.passfile.lstat()
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode)!=0o600 or info.st_uid!=os.geteuid() or info.st_nlink!=1:
            raise PermissionError("Invalid local PostgreSQL passfile")
        environment={"PATH":"/usr/bin:/bin","LC_ALL":"C","PGPASSFILE":str(self.passfile),"PGCONNECT_TIMEOUT":"5"}
        output=subprocess.run([self.binary,"--version"],env=environment,capture_output=True,timeout=5,check=True).stdout
        if not re.match(rb"^pg_dump \(PostgreSQL\) 17(?:\.|\s)",output):
            raise InvalidTransition("Expected the reviewed PG17 dump executable")
        arguments=[self.binary,"--no-password","--format=custom","--schema=beta","--lock-wait-timeout=5000","--snapshot="+snapshot,
                   "--host="+self.host,"--port="+str(self.port),"--username=personal_backup","--dbname="+_DATABASE]
        with subprocess.Popen(arguments,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,env=environment) as proc:
            try:
                yield proc.stdout
                if proc.wait(timeout=15)!=0:
                    raise InvalidTransition("Consistent PostgreSQL export failed")
            except BaseException:
                proc.kill()
                proc.wait()
                raise


def daily(journal, adapter, *, now, clock, spool, certificate, certificate_sha256):
    if not isinstance(now,datetime) or now.utcoffset() is None or type(clock) is not time or clock.tzinfo is not None:
        raise ValueError("Use a zoned checkpoint time")
    if now.astimezone(IST).time()<clock:
        return None
    with journal.hold_authority_tip(), adapter.park():
        return capture(journal,now=now,clock=clock,state_root=adapter.state_root,spool=spool,
                       certificate=certificate,certificate_sha256=certificate_sha256,
                       observe=adapter.observe,dump=adapter.dump)


def health(connection_factory, *, journal_root, key, tip, now_ns):
    """A bounded aggregate probe. Treat database outage and stale history separately."""
    from psycopg import OperationalError, errors
    from dincharya.authority_journal import JournalError

    try:
        with connection_factory() as connection:
            _identity(connection,"personal_observer")
            with connection.transaction():
                connection.execute("SET TRANSACTION READ ONLY")
                row=connection.execute("SELECT * FROM beta.health()").fetchone()
                maintenance=connection.execute("""SELECT EXISTS(SELECT FROM pg_locks l JOIN pg_stat_activity a USING(pid)
                    WHERE a.datname=current_database() AND a.usename='personal_backup' AND l.granted
                    AND l.locktype='advisory' AND l.classid=943821 AND l.objsubid=2 AND l.objid IN (1,2))""").fetchone()
    except errors.InsufficientPrivilege:
        return {"status":"observer_denied"}
    except (OSError,OperationalError,InvalidTransition):
        return {"status":"database_unavailable"}
    if (maintenance not in ((True,),(False,)) or row is None or len(row)!=7 or any(type(value) is not bool for value in row[:3])
            or any(type(value) is not int or value<0 for value in row[3:])):
        return {"status":"database_probe_invalid"}
    try:
        manifest,_=_read_manifest(private_root(journal_root),key)
        if manifest["head"]!=tip.read():
            return {"status":"journal_unconfirmed"}
        if not 0<=now_ns-manifest["scrubbed_ns"]<=SCRUB_MAX_AGE_NS:
            return {"status":"journal_scrub_required"}
    except (OSError,JournalError,ValueError):
        return {"status":"journal_unconfirmed"}
    enabled,poller,worker,pending,uncertain,unsettled,age=row
    return dict(status="maintenance" if maintenance==(True,) else "available",enabled=enabled,poller=poller,worker=worker,
                due=pending,uncertain=uncertain,ui_unsettled=unsettled,oldest_due_seconds=age)


def scrub_parked(adapter, journal_root, key, tip):
    """An attended full scrub. An unconfirmed starting tip cannot refresh its age."""
    with adapter.park():
        before=tip.read()
        SegmentedJournal.scrub(private_root(journal_root),key,trusted_head=before)
        if tip.read()!=before:
            raise InvalidTransition("Independent tip changed during integrity scrub")
