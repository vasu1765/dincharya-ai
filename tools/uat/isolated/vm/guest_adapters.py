"""Native guest adapters for the Level 2 control agents (L2R-GUEST-ADAPTERS-01).

`ADAPTERS` is what `guest_native.load_adapters` imports. `ADAPTERS.app(stage_dir)` returns exactly the six components
`guest_native.APP_COMPONENTS`; `ADAPTERS.client(stage_dir)` returns the reviewed `userclient.TelethonUserClient`; and
`ADAPTERS.teardown(role, stage_dir, stop)` is the G-1 witness (`guest_witness.GuestTeardown`).

Every external effect goes through an injectable collaborator (`runner` for psql, `spawn`/`kill` for the worker child,
`connect_worker` for the journal quarantine, file-system roots) so offline tests use fakes. Importing this module opens no
connection, starts no process and does not import Telethon (that happens lazily inside `TelethonUserClient.connect`).
Credential values are read only by `client()`, through the same boundary types as the host (`Secret`, `SessionMaterial`,
`MTProtoCredentials`), and are never logged, returned or placed in an exception.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import stat
import subprocess
import threading
import time

from dincharya.journal_delivery import Claim
from dincharya.journal_delivery_pg import PostgresJournalDelivery

from ..telegram import l2r_protocol as proto, receipts
from ..telegram.config import BOT_USERNAME
from ..telegram.credentials import MTProtoCredentials, Secret, SessionMaterial
from ..telegram.e2e import MTPROTO_DCS
from ..telegram.l2r_protocol import GuestOutcome
from ..telegram.userclient import TelethonUserClient
from . import Refused, require
from .app_evidence import READS
from .custody import FIELDS
from .guest_witness import GuestTeardown, consumer_uids

GUEST_CONFIG = "/etc/dincharya-l2/agent.json"         # provision.GUEST_CONFIG (asserted equal by the offline tests)
AGENT_USER, WORKER_USER = "dincharya-l2-agent", "dincharya-l2-worker"
PSQL = "/usr/bin/psql"
WORKER_ARGV = ("/usr/bin/python3", "-I", "-B", "-m", "dincharya.personal_service", "--recorded")
WORKER_MARKER = "dincharya.personal_service"
WORKER_LOGIN = "personal_worker"
POSTGRES_PORT = "5432"
KILL_WAIT_S = 10.0
SNAPSHOT_WINDOW_S = 10.0
SYSTEM_ID = re.compile(r"[1-9][0-9]{0,19}")
APP_CONFIG_KEYS = {"version", "role", "virtual", "port", "control_port", "credential_device", "stage_dir", "bot_id",
                   "bot_username", "bot_api_host", "evidence_login", "evidence_socket_dir", "evidence_database"}


# --- shared helpers ----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Completed:
    returncode: int
    stdout: str


def subprocess_runner(argv, *, input, timeout, env):
    """The only process runner: fixed argv, no shell, stderr discarded (it may name connection details)."""
    try:
        done = subprocess.run(list(argv), input=input, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                              timeout=timeout, env=dict(env), check=False, shell=False)
    except subprocess.TimeoutExpired:
        raise TimeoutError from None
    return Completed(done.returncode, done.stdout)


def start_ticks(proc_root, pid):
    """Field 22 of /proc/<pid>/stat (process start time in clock ticks); the comm field may contain spaces."""
    with open(f"{proc_root}/{pid}/stat", "rb") as stream:
        raw = stream.read(4096).decode("ascii", "replace")
    return int(raw.rsplit(")", 1)[1].split()[19])


@dataclass(frozen=True)
class AppConfig:
    login: str
    socket_dir: str
    database: str
    bot_api_host: str


def load_app_config(path=GUEST_CONFIG):
    try:
        value = json.loads(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        raise Refused("guest configuration unavailable") from None
    require(type(value) is dict and set(value) == APP_CONFIG_KEYS and value["role"] == "app" and value["version"] == 1
            and all(isinstance(value[k], str) and value[k] for k in
                    ("evidence_login", "evidence_socket_dir", "evidence_database", "bot_api_host"))
            and value["evidence_socket_dir"].startswith("/"), "guest configuration differs")
    return AppConfig(value["evidence_login"], value["evidence_socket_dir"], value["evidence_database"],
                     value["bot_api_host"])


# --- Cluster ----------------------------------------------------------------------------------------------------------
class PostgresCluster:
    """System identifier through the read-only evidence login; postmaster identity from the socket lock file and /proc."""

    def __init__(self, config, runner, *, proc_root="/proc", port=POSTGRES_PORT, monotonic=time.monotonic):
        self.config, self.runner, self.proc_root, self.port, self.monotonic = config, runner, proc_root, port, monotonic

    def system_id(self, deadline=None):
        limit = 10.0 if deadline is None else deadline - self.monotonic()
        if limit <= 0:
            raise TimeoutError
        done = self.runner(psql_argv(self.config), input="SELECT system_identifier::text FROM pg_control_system();\n",
                           timeout=limit + 2, env=psql_env())
        text = done.stdout.strip()
        require(done.returncode == 0 and SYSTEM_ID.fullmatch(text), "cluster identity unavailable")
        return text

    def identity(self):
        system_id = self.system_id()
        try:
            lock = Path(self.config.socket_dir, f".s.PGSQL.{self.port}.lock").read_text(encoding="ascii")
            pid = int(lock.splitlines()[0].strip())
            ticks = start_ticks(self.proc_root, pid)
        except (OSError, ValueError, IndexError):
            raise Refused("postmaster identity unavailable") from None
        return proto.cluster_fact({"system_id": system_id, "postmaster_pid": pid, "postmaster_start_ticks": ticks})


def psql_argv(config):
    return [PSQL, "--no-psqlrc", "--no-password", "--quiet", "--tuples-only", "--no-align", "--set=ON_ERROR_STOP=1",
            "--host", config.socket_dir, "--username", config.login, "--dbname", config.database, "--file", "-"]


def psql_env():
    return {"PATH": "/usr/bin:/bin", "PGCONNECT_TIMEOUT": "10", "PGAPPNAME": "dincharya-l2-evidence"}


# --- evidence reader ----------------------------------------------------------------------------------------------------
class EvidenceReader:
    """Executes ONLY the pinned `READS` statements in one REPEATABLE READ READ ONLY transaction over the local socket.

    The read-only provisioned role and the system identifier are re-checked in the same transaction as the statement;
    the statement text is never supplied by a request. `journal_check(snapshot)` is the optional authenticated-journal
    join (`app_evidence.check_journal` with host-held custody); without custody the host oracle remains the authority.
    """

    def __init__(self, config, runner, cluster, process, witness, *, journal_check=None, monotonic=time.monotonic):
        self.config, self.runner, self.cluster, self.process, self.witness = config, runner, cluster, process, witness
        self.journal_check, self.monotonic = journal_check, monotonic

    def _query(self, statement, deadline):
        require(statement in READS, "unreviewed evidence statement")
        left = deadline - self.monotonic()
        if left <= 0:
            raise TimeoutError
        expected = self.cluster.system_id(deadline)
        left = deadline - self.monotonic()
        if left <= 0:
            raise TimeoutError
        script = ("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
                  f"SET LOCAL statement_timeout = {max(1, int(left * 1000))};\n"
                  "SELECT system_identifier::text || '|' || current_user::text || '|' || "
                  "current_setting('transaction_read_only') FROM pg_control_system();\n"
                  f"{READS[statement]};\nCOMMIT;\n")
        done = self.runner(psql_argv(self.config), input=script, timeout=left + 2, env=psql_env())
        require(done.returncode == 0, "evidence query failed")
        head, _, rest = done.stdout.partition("\n")
        require(head.strip() == f"{expected}|{self.config.login}|on", "evidence database boundary differs")
        value = json.loads(rest)
        require(type(value) is dict, "evidence value is not an object")
        return value

    def snapshot(self, deadline):
        return receipts.parse_snapshot(self._query("snapshot", deadline))

    def read(self, statement, deadline):
        value = self._query(statement, deadline)
        if statement == "snapshot":
            snapshot = receipts.parse_snapshot(value)
            if self.journal_check is not None:
                self.journal_check(snapshot)
        return value

    def status(self, deadline):
        snapshot = self.snapshot(deadline)
        return {"app": self.process.app_state(), "worker": self.process.worker_state(), "cursor": snapshot["cursor"],
                "updates": self.witness.update_facts(), "sent": self.witness.sent_facts()}


# --- reservations -------------------------------------------------------------------------------------------------------
class SnapshotReservations:
    """The exact reserved slot, attempt, operation and lease token of a rule, from the independent SQL snapshot."""

    def __init__(self, reader, cluster, *, monotonic=time.monotonic):
        self.reader, self.cluster, self.monotonic = reader, cluster, monotonic

    def reservation(self, rule):
        snapshot = self.reader.snapshot(self.monotonic() + SNAPSHOT_WINDOW_S)
        try:
            lease = receipts.lease_of(snapshot, rule)
        except receipts.Inconclusive:
            return None
        slot = next(s for s in receipts.rule_slots(snapshot, rule) if s["id"] == lease["slot"])
        if slot["attempts"] < 1 or len(lease["operations"]) != 1:
            return None
        row = next(r for r in snapshot["delivery_reservation"] if r["operation"] == lease["operations"][0])
        return {"database": self.cluster.identity()["system_id"], "slot": slot["id"], "attempt": slot["attempts"],
                "operation": row["operation"], "lease_token": row["lease"], "lease": lease}


# --- transport witness ----------------------------------------------------------------------------------------------------
class GuestTransportWitness:
    """Records the settlement-barrier witness and the bot-side facts the external Bot API wrapper reports.

    The byte-level wrapper (a TLS-terminating forwarder in front of the worker's Bot API stream) calls
    `observe_request` before forwarding a send, then `observe_response` at the first upstream response byte; a True
    return means WITHHOLD the response from the worker until `released` becomes True. Only the single send of the armed
    reminder (one with an exact reservation) is held; every other send is recorded and forwarded. The wrapper itself is
    native-only and not part of this module.
    """

    def __init__(self, identity, *, wall=time.time):
        self.identity, self.wall = identity, wall
        self.lock = threading.Lock()
        self.rule = self.pending = self.held = self.last_held = None
        self.released = False
        self._events, self._sent, self._updates = [], [], []

    def arm(self, rule):
        with self.lock:
            require(self.rule is None, "witness is already armed")
            self.rule = rule

    def events(self):
        with self.lock:
            return [dict(e) for e in self._events]

    def record(self, kind, *, pid, start_ticks, wall):
        reserved = self.identity(self.rule) if self.rule is not None else None
        if reserved is None:
            raise GuestOutcome("refused")
        with self.lock:
            event = {"seq": len(self._events) + 1, "kind": kind, "operation": reserved["operation"],
                     "attempt": reserved["attempt"], "lease_token": reserved["lease_token"], "pid": pid,
                     "start_ticks": start_ticks, "wall": float(wall)}
            proto.witness_event(event)
            self._events.append(event)
            return dict(event)

    def observe_request(self, method, chat_id, text):
        """Called before forwarding a send. Armed and reserved: `send-begin`."""
        digest = sha256(text.encode("utf-8")).hexdigest()
        armed = self.rule is not None and self.held is None and not self.released and self.identity(self.rule) is not None
        if armed:
            self.record("send-begin", pid=0, start_ticks=0, wall=self.wall())
        self.pending = {"method": method, "chat_id": chat_id, "text_sha256": digest, "armed": armed}

    def observe_response(self, message_id, date):
        """First upstream response byte of the pending send; True = withhold it (settlement barrier)."""
        pending, self.pending = self.pending, None
        require(pending is not None, "response without a request")
        fact = proto.sent_fact({"message_id": message_id, "chat_id": pending["chat_id"],
                                "text_sha256": pending["text_sha256"], "date": float(date), "method": pending["method"]})
        if pending["armed"]:
            self.record("transport-ack", pid=0, start_ticks=0, wall=self.wall())
            self.record("barrier-held", pid=0, start_ticks=0, wall=self.wall())
            with self.lock:
                self.held = self.last_held = fact
            return True
        with self.lock:
            self._sent = [*self._sent, fact][-proto.MAX_UPDATES:]
        return False

    def observe_update(self, fact):
        """One inbound update as the poller processed it (strictly increasing ids)."""
        proto.update_fact(fact)
        with self.lock:
            require(not self._updates or fact["update_id"] > self._updates[-1]["update_id"], "updates must increase")
            self._updates = [*self._updates, dict(fact)][-proto.MAX_UPDATES:]

    def sent_fact(self):
        with self.lock:
            return dict(self.last_held) if self.last_held is not None else None

    def sent_facts(self):
        with self.lock:
            return [dict(f) for f in self._sent]

    def update_facts(self):
        with self.lock:
            return [dict(f) for f in self._updates]

    def release(self):
        with self.lock:
            held, self.held = self.held, None
        if held is not None:
            self.record("barrier-released", pid=0, start_ticks=0, wall=self.wall())
        self.released = True


# --- worker process -------------------------------------------------------------------------------------------------------
class ReminderWorker:
    """The reviewed reminder worker as one child process: start, exact identity, SIGKILL with proof of death, stop."""

    def __init__(self, argv=WORKER_ARGV, *, spawn=subprocess.Popen, kill=os.kill, proc_root="/proc", env=None,
                 wall=time.time):
        self.argv, self.spawn, self.kill_fn, self.proc_root, self.wall = tuple(argv), spawn, kill, proc_root, wall
        self.env = dict(env) if env is not None else {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}
        self.child, self.killed, self.stopped = None, False, False

    def start(self):
        require(self.child is None, "worker already started")
        self.child = self.spawn(list(self.argv), env=self.env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True, shell=False)
        return self.current()

    def alive(self):
        return self.child is not None and self.child.poll() is None

    def current(self):
        if not self.alive():
            raise GuestOutcome("refused")
        return {"pid": self.child.pid, "start_ticks": start_ticks(self.proc_root, self.child.pid)}

    def kill(self, pid, ticks):
        if not self.alive() or self.child.pid != pid or start_ticks(self.proc_root, pid) != ticks:
            raise GuestOutcome("refused")        # only the exact leased worker instance is ever killed
        self.kill_fn(pid, signal.SIGKILL)
        wall = self.wall()
        try:
            self.child.wait(timeout=KILL_WAIT_S)
        except subprocess.TimeoutExpired:
            return {"gone": False, "wall": wall}
        gone = self.child.poll() is not None and not os.path.exists(f"{self.proc_root}/{pid}/stat")
        self.killed = self.killed or gone
        return {"gone": gone, "wall": wall}

    def stop(self):
        if self.alive():
            self.kill_fn(self.child.pid, signal.SIGTERM)
            try:
                self.child.wait(timeout=KILL_WAIT_S)
            except subprocess.TimeoutExpired:
                self.kill_fn(self.child.pid, signal.SIGKILL)
                try:
                    self.child.wait(timeout=KILL_WAIT_S)
                except subprocess.TimeoutExpired:
                    return False
        if self.child is not None and self.child.stdin is not None:
            try:
                self.child.stdin.close()
            except OSError:
                pass
        self.stopped = True
        return True

    def worker_state(self):
        return "running" if self.alive() else "killed" if self.killed and not self.stopped else "stopped"

    def app_state(self):
        return self.worker_state()


# --- fencer ----------------------------------------------------------------------------------------------------------------
class JournalFencer:
    """Same-database quarantine through the reviewed journal store (`PostgresJournalDelivery.quarantine`); never a resend."""

    def __init__(self, connect_worker, process):
        self.connect_worker, self.process = connect_worker, process

    def quarantine(self, handoff):
        connection = self.connect_worker()
        try:
            row = connection.execute(
                "SELECT epoch::text, to_char(starts AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"'), minutes "
                "FROM beta.journal_delivery_reservation WHERE operation = %s::uuid AND lease = %s::uuid",
                (handoff["operation"], handoff["lease_token"])).fetchone()
            require(row is not None, "reservation to quarantine not found")
            claim = Claim(row[0], handoff["rule"], row[1], row[2], handoff["lease_token"], handoff["attempt"])
            done = PostgresJournalDelivery(object(), connection).quarantine(claim, handoff["operation"])
        finally:
            try:
                connection.close()
            except Exception:
                pass
        return {"quarantined": done is True, "worker_fenced": not self.process.alive()}


def psycopg_worker_connector(config, login=WORKER_LOGIN):
    """Default connection factory (lazy psycopg, autocommit, local socket, no password)."""
    def connect():
        import psycopg
        return psycopg.connect(host=config.socket_dir, dbname=config.database, user=login, autocommit=True,
                               connect_timeout=10)
    return connect


# --- staged credentials (client) ---------------------------------------------------------------------------------------------
def read_staged(stage_dir, name, limit):
    """Private regular file read without following links; bytes stay in memory only."""
    try:
        fd = os.open(os.path.join(stage_dir, name), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        raise Refused("staged credential unavailable") from None
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077 and 0 < info.st_size <= limit,
                "staged credential is not a private regular file")
        raw = b""
        while len(raw) < info.st_size:
            chunk = os.read(fd, info.st_size - len(raw))
            require(bool(chunk), "staged credential truncated")
            raw += chunk
        return raw
    finally:
        os.close(fd)


def parse_mtproto(raw):
    try:
        text = raw.decode("ascii")
        value = json.loads(text[:-1] if text.endswith("\n") else text)
    except ValueError:
        raise Refused("mtproto credential is malformed") from None
    require(isinstance(value, dict) and set(value) == {"api_id", "api_hash"} and type(value["api_id"]) is int
            and 0 < value["api_id"] < 2**31 and isinstance(value["api_hash"], str)
            and re.fullmatch(r"[0-9a-f]{32}", value["api_hash"]), "mtproto credential is malformed")
    return MTProtoCredentials(value["api_id"], Secret(value["api_hash"]))


def parse_session(raw):
    """Same checks as `credentials.read_session`, over the staged bytes (deserialized in memory, never opened by path)."""
    require(raw.startswith(b"SQLite format 3\x00"), "test-user session is not a SQLite session")
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(raw)
        rows = db.execute("SELECT dc_id, server_address, port, auth_key FROM sessions").fetchall()
    except sqlite3.Error:
        raise Refused("test-user session is malformed") from None
    finally:
        db.close()
    require(len(rows) == 1, "test-user session must hold exactly one authorization")
    dc_id, address, port, key = rows[0]
    require(type(dc_id) is int and 1 <= dc_id <= 5 and isinstance(address, str)
            and re.fullmatch(r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}", address) and port == 443
            and isinstance(key, bytes) and len(key) == 256, "test-user session is not a usable IPv4 authorization")
    return SessionMaterial(dc_id, address, port, Secret(key))


# --- the adapters module surface -----------------------------------------------------------------------------------------------
class Adapters:
    def __init__(self, *, runner=subprocess_runner, spawn=subprocess.Popen, kill=os.kill, connect_worker=None,
                 config_path=GUEST_CONFIG, proc_root="/proc", wall=time.time, monotonic=time.monotonic,
                 worker_argv=WORKER_ARGV, journal_check=None, getpwnam=None, teardown_roots=None):
        self.runner, self.spawn, self.kill, self.connect_worker = runner, spawn, kill, connect_worker
        self.config_path, self.proc_root, self.wall, self.monotonic = config_path, proc_root, wall, monotonic
        self.worker_argv, self.journal_check, self.getpwnam = worker_argv, journal_check, getpwnam
        self.teardown_roots = dict(teardown_roots or {})
        self.process = None

    def app(self, stage_dir):
        config = load_app_config(self.config_path)
        cluster = PostgresCluster(config, self.runner, proc_root=self.proc_root, monotonic=self.monotonic)
        process = ReminderWorker(self.worker_argv, spawn=self.spawn, kill=self.kill, proc_root=self.proc_root,
                                 wall=self.wall)
        self.process = process
        reservations = SnapshotReservations(None, cluster, monotonic=self.monotonic)
        witness = GuestTransportWitness(lambda rule: reservations.reservation(rule), wall=self.wall)
        reader = EvidenceReader(config, self.runner, cluster, process, witness, journal_check=self.journal_check,
                                monotonic=self.monotonic)
        reservations.reader = reader
        try:
            process.start()
        except OSError:
            raise Refused("worker could not be started") from None
        connector = self.connect_worker or psycopg_worker_connector(config)
        return {"reader": reader, "witness": witness, "process": process, "cluster": cluster,
                "reservations": reservations, "fencer": JournalFencer(connector, process)}

    def client(self, stage_dir):
        limits = dict(FIELDS["client"])
        session = parse_session(read_staged(stage_dir, "mtproto-session", limits["mtproto-session"]))
        mtproto = parse_mtproto(read_staged(stage_dir, "mtproto-api", limits["mtproto-api"]))
        return TelethonUserClient(session, mtproto, BOT_USERNAME, MTPROTO_DCS)

    def teardown(self, role, stage_dir, stop):
        uids = consumer_uids((AGENT_USER, WORKER_USER), self.getpwnam)
        return GuestTeardown(stage_dir=stage_dir, stop=stop, markers=(WORKER_MARKER,), consumer_uids=uids,
                             proc_root=self.proc_root, **self.teardown_roots).run(role)


ADAPTERS = Adapters()
