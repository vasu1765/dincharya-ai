"""Level 3 operational acceptance: shared checks and the disposable rehearsal cases.

The rehearsal reuses the L2 harness (runner.Env, stage provisioning, the local Bot API stand-in and the real
`dincharya.daily_live` worker) on a PostgreSQL 17 container whose data directory is a named Docker volume, so the
database survives container restarts exactly like the laptop's persistent volume. Backup and restoration reuse the
release tooling in scripts/rehearse-release-migration.py (inventory, capture record shape and `verify_restore`).
See docs/engineering/L3-OPERATIONAL-ACCEPTANCE.md."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import secrets
import subprocess
import sys
import tempfile
import time

from dincharya.telegram_ui import clock as ui_clock

from . import cases as c, pg as pgmod, stage as stg
from .runner import Env, free_port

REPO = pgmod.REPO
PREFIX = "dincharya-l3test-"
LABEL = "org.dincharya.l3test"
RESTORE_LABEL = "org.dincharya.attended-maintenance-restore"   # the release restore scratch label (verify_restore)
IST = c.IST
Fail, check, tag = c.Fail, c.check, c.tag

# The payload of `scripts/daily-backup.sh --spool` (its last three commands). The rehearsal runs exactly these against
# the disposable container; the script's production identity pins (image, compose project labels) are exercised in
# attended mode only. tests/test_l3test.py fails if the script's payload lines drift from these.
BACKUP_PAYLOAD = (
    'docker exec "$id" pg_dump -U personal_backup -Fc dincharya_personal_candidate > "$tmp/dump"',
    'docker exec -i "$id" pg_restore -l < "$tmp/dump" >/dev/null',
    'PYTHONPATH=. python3 -B -m dincharya.beta_archive "$dest" "$cert" "$pin" < "$tmp/dump"',
)


def rehearse_module(repo=REPO):
    """scripts/rehearse-release-migration.py as a namespace (inventory, reader, verify_restore, ...)."""
    from tools.uat.isolated.environment import rehearsal
    return rehearsal(repo)


def canonical(value):
    from dincharya.authority_journal import canonical as _canonical
    return _canonical(value)


# -- persistent disposable PostgreSQL ------------------------------------------------------------------------------
class PersistentPostgres(pgmod.Postgres):
    """The L2 disposable server with a named data volume and a fixed loopback port, so `docker restart`, `docker kill` +
    `docker start` keep both the data and the address the worker was configured with."""

    def __init__(self, source=None):
        super().__init__()
        self.name = PREFIX + secrets.token_hex(4)
        self.volume = self.name + "-data"
        self.host_port = free_port()
        self.source = Path(source) if source else None
        self.volume_created = False
        self.applied = 0

    def run_args(self):
        return ["docker", "run", "-d", "--pull", "never", "--name", self.name, "--label", f"{LABEL}={self.name}",
                "-p", f"127.0.0.1:{self.host_port}:5432", "--memory", "1g",
                "--mount", f"type=volume,src={self.volume},dst=/var/lib/postgresql/data",
                "-e", "POSTGRES_PASS"+"WORD=" + self.admin_pw, "-e", "POSTGRES_DB=" + pgmod.DB,
                pgmod.IMAGE, "-c", "max_connections=60"]

    def start(self):
        reason = pgmod.docker_ready()
        if reason:
            raise pgmod.DockerUnavailable(reason)
        self.volume_created = True   # from here on cleanup removes exactly this volume name
        subprocess.run(["docker", "volume", "create", "--label", f"{LABEL}={self.name}", self.volume],
                       check=True, capture_output=True, timeout=60)
        return super().start()

    installed = None    # apply only this many files of the chain (the e0035 release already on the laptop)

    def migration_files(self):
        if self.source is None:
            return super().migration_files()[:self.installed]
        from tools.uat.isolated.environment import migration_phases   # validates every pin of the exported checkout
        return [self.source / path for _, files in migration_phases(self.source, final_schema=True) for path, _ in files]

    def migrate(self):
        self.applied = super().migrate()
        return self.applied

    def wait_ready(self, timeout=90):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.authenticated():
                return
            time.sleep(0.5)
        raise RuntimeError("PostgreSQL did not come back")

    def docker(self, *args, timeout=120):
        return subprocess.run(["docker", *args], check=True, capture_output=True, text=True, timeout=timeout).stdout

    def restart(self):
        """Clean restart (`docker restart`: SIGTERM, then start) of the same container and volume."""
        self.docker("restart", "-t", "30", self.name)
        self.wait_ready()

    def crash(self):
        """Unclean stop (`docker kill`: SIGKILL, crash recovery on start) of the same container and volume."""
        self.docker("kill", self.name)
        self.docker("start", self.name)
        self.wait_ready()

    def data_mounts(self):
        mounts = json.loads(self.docker("inspect", "-f", "{{json .Mounts}}", self.name) or "[]")
        return [(m.get("Type"), m.get("Name"), m.get("Destination")) for m in mounts]

    def remove(self, run=subprocess.run, settle=10):
        problems = []
        self.volumes = []   # the one volume is expected here and removed below, by exact name
        try:
            super().remove(run=run, settle=settle)
        except pgmod.CleanupError as exc:
            problems.append(str(exc))
        if self.volume_created:
            self.volume_created = False
            removal = run(["docker", "volume", "rm", "-f", self.volume], capture_output=True, text=True, timeout=60)
            left = run(["docker", "volume", "inspect", self.volume], capture_output=True, text=True, timeout=30)
            if left.returncode == 0:
                problems.append(f"volume {self.volume} still present; docker volume rm rc={removal.returncode}: "
                                f"{(removal.stderr or '').strip()[-300:]}")
        if problems:
            raise pgmod.CleanupError("; ".join(problems))


def psql_text(container, statement, role="postgres", timeout=120):
    """Run SQL in the container over its local socket; unaligned tuples-only text output."""
    run = subprocess.run(["docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", role,
                          "-d", pgmod.DB], input=statement.encode(), capture_output=True, timeout=timeout)
    if run.returncode:
        raise RuntimeError(f"psql as {role} failed: {run.stderr.decode(errors='replace')[-400:]}")
    return run.stdout.decode().strip()


HEALTH_KEYS = ("enabled", "poller", "worker", "pending", "uncertain", "ui_unsettled", "oldest_due_seconds")


def health(container, script):
    """scripts/daily-health.sh, unchanged, inside the database container (as personal_observer over the socket)."""
    with open(script, "rb") as handle:
        run = subprocess.run(["docker", "exec", "-i", container, "bash", "-s"], stdin=handle, capture_output=True,
                             timeout=60)
    if run.returncode:
        raise RuntimeError("daily-health.sh failed: " + run.stderr.decode(errors="replace")[-300:])
    return parse_health(run.stdout.decode())


def parse_health(text):
    value = json.loads(text.strip().splitlines()[-1])
    if set(value) != set(HEALTH_KEYS):
        raise ValueError(f"unexpected health fields {sorted(value)}")
    return value


CATALOG = ("SELECT count(*)||'|'||md5(coalesce(string_agg(pg_get_functiondef(p.oid),E'\\n' ORDER BY "
           "p.oid::regprocedure::text COLLATE \"C\"),'')) FROM pg_proc p WHERE p.pronamespace='beta'::regnamespace "
           "AND p.prokind IN ('f','p');")
# Objects introduced late in each phase of the pinned 56-file chain (base 0032, release, Gregorian e0036_00 and
# e0036_01, lunar e0037_00): their presence reads the chain back from the catalog.
def _function(name):
    return f"(SELECT min(oid) FROM pg_proc WHERE pronamespace='beta'::regnamespace AND proname='{name}')"


CHAIN_MARKERS = ("to_regclass('beta.journal_grant_abort')", "to_regclass('beta.occurrence_dismissal_prompt')",
                 _function("gregorian_dates"), "to_regclass('beta.gregorian_occurrence_edit')",
                 _function("lunar_window_first"))


def catalog(container):
    """Schema readback: the beta function definitions and table layout (from the release tooling's inventory)."""
    functions = psql_text(container, CATALOG)
    markers = psql_text(container, "SELECT " + " AND ".join(f"{m} IS NOT NULL" for m in CHAIN_MARKERS) + ";")
    return dict(functions=functions, chain_markers=markers == "t")


def database_state(container, rehearse=None):
    """Catalog plus every beta table's row count and digest and every sequence position (as the release capture)."""
    rehearse = rehearse or rehearse_module()
    columns, fingerprints, sequences = rehearse["inventory"](lambda s: psql_text(container, s))
    return dict(catalog=catalog(container), columns=columns, fingerprints=fingerprints, sequences=sequences)


def summarize(state):
    return dict(tables=len(state["fingerprints"]), rows=sum(n for n, _ in state["fingerprints"].values()),
                functions=int(state["catalog"]["functions"].split("|")[0]), chain=state["catalog"]["chain_markers"])


# -- backup and restoration (shared by both modes) -----------------------------------------------------------------
def private_dir(path):
    return stg.private_dir(path)


def throwaway_recipient(directory):
    """A synthetic CMS recipient: certificate, passphrase-protected key and the passphrase (rehearsal only)."""
    d = private_dir(directory)
    passphrase = secrets.token_hex(16).encode()
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-keyout", str(d / "recovery.pem"),
                    "-out", str(d / "recipient.pem"), "-subj", "/CN=l3test-recipient", "-days", "2",
                    "-passout", "stdin"], input=passphrase + b"\n", check=True, capture_output=True, timeout=60)
    for name in ("recovery.pem", "recipient.pem"):
        os.chmod(d / name, 0o600)
    return d / "recipient.pem", d / "recovery.pem", passphrase


def payload_backup(container, spool, certificate, pin, repo=REPO):
    """BACKUP_PAYLOAD against a disposable container: plaintext only in a /dev/shm temp dir, sealed by beta_archive."""
    with tempfile.TemporaryDirectory(prefix="dincharya-daily.", dir="/dev/shm") as tmp:
        dump = Path(tmp) / "dump"
        with dump.open("xb") as sink:
            subprocess.run(["docker", "exec", container, "pg_dump", "-U", "personal_backup", "-Fc", pgmod.DB],
                           stdout=sink, stderr=subprocess.PIPE, check=True, timeout=600)
        with dump.open("rb") as source:
            subprocess.run(["docker", "exec", "-i", container, "pg_restore", "-l"], stdin=source,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, timeout=600)
        with dump.open("rb") as source:
            out = subprocess.run([sys.executable, "-B", "-m", "dincharya.beta_archive", str(spool), str(certificate), pin],
                                 stdin=source, capture_output=True, check=True, timeout=600, cwd=repo,
                                 env={"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(repo),
                                      "PYTHONDONTWRITEBYTECODE": "1"}).stdout
    return out


def backup_and_verify(container, work, operator_root, backup, revision, recipient, rehearse=None):
    """Capture (as the release `capture --schema release`), back up, and restore-verify (the release `verify_restore`).

    `backup(container, spool, certificate, pin) -> stdout` produces the ciphertext; `recipient` is
    (certificate, recovery key, passphrase). Requires STOP in `operator_root` (the parked state). Returns the
    verification record plus the archive digest; raises on any inequality."""
    R = rehearse or rehearse_module()
    certificate, key, passphrase = recipient
    private_dir(work)
    spool, output = private_dir(Path(work) / "spool"), private_dir(Path(work) / "verification")
    pin = sha256(Path(certificate).read_bytes()).hexdigest()
    live = R["reader"](container, "personal_backup")
    check(live(R["SCHEMA_RELEASE"]) == "t", "database is not at the release schema")
    check(live(R["SENDING"]) == "t", "a delivery attempt is in flight; back up a parked database")

    def state():
        return R["inventory"](live), json.loads(live("SELECT beta.cutover_baseline();"))

    (columns, fingerprints, sequences), baseline = first = state()
    out = backup(container, spool, certificate, pin)
    digest = json.loads(out.decode().strip().splitlines()[-1])["ciphertext_sha256"]
    R["_ciphertext"](spool, digest)
    check(state() == first, "database changed during the backup")
    record = canonical(dict(scope=R["SCOPE_RELEASE"], revision=revision, container=container, archive_sha256=digest,
                            captured_ns=time.time_ns(), columns=columns, fingerprints=fingerprints,
                            sequences=sequences, baseline=baseline))
    stg.private_file(spool / f"{digest}.capture.json", record)
    now = int(time.time())
    plan = dict(scope="l3 restore verification", revision=revision, opens=now - 1, expires=now + 1800,
                operator_root=str(operator_root), archive_root=str(spool), archive_sha256=digest,
                capture_sha256=sha256(record).hexdigest(), recipient_pem=str(certificate), recipient_sha256=pin,
                recovery_key=str(key), recovery_key_sha256=sha256(Path(key).read_bytes()).hexdigest())
    previous = os.umask(0o077)   # as the release tool's main(): every staged recovery file is owner-only
    try:
        result = R["verify_restore"](plan, output, passphrase)
    finally:
        os.umask(previous)
    check(result["inventory_equal"] and result["history_equal"], f"restore verification failed: {result}")
    return dict(result, archive_sha256=digest, capture_sha256=plan["capture_sha256"])


def scoped_inventory():
    """Docker resources that only this suite creates: L3 containers and volumes, and release restore scratches."""
    def ids(*args):
        run = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=30)
        if run.returncode:
            raise RuntimeError("docker inventory failed: " + run.stderr.strip()[-200:])
        return sorted(run.stdout.split())
    return dict(containers=ids("ps", "-a", "--format", "{{.Names}}", "--filter", f"name={PREFIX}"),
                volumes=ids("volume", "ls", "-q", "--filter", f"name={PREFIX}"),
                restore_scratches=ids("ps", "-a", "-q", "--filter", f"label={RESTORE_LABEL}"))


# -- rehearsal environment -----------------------------------------------------------------------------------------
class L3Env(Env):
    def __init__(self, keep_on_failure=False, base_dir=None):
        super().__init__(keep_on_failure=keep_on_failure, base_dir=base_dir, pg=PersistentPostgres(), prefix="l3test-")
        self.networks = []
        self.extra = []   # duplicate worker processes and the like, stopped before the database is removed

    def export(self, revision):
        """A clean checkout of `revision` (git archive), as a fresh laptop install would have; the worker runs from it."""
        target = private_dir(self.run_dir / "checkout")
        archive = subprocess.run(["git", "-C", str(REPO), "archive", "--format=tar", revision], capture_output=True,
                                 check=True, timeout=120).stdout
        subprocess.run(["tar", "-x", "-C", str(target)], input=archive, check=True, timeout=120)
        commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", revision + "^{commit}"], capture_output=True,
                                text=True, check=True).stdout.strip()
        self.source = target
        self.pg.source = target
        return commit

    def up(self, api=None):
        super().up(api)
        # The disposable database mirrors the laptop's provisioning of the read-only operational roles.
        self.admin.execute("ALTER ROLE personal_observer LOGIN")
        self.admin.execute("ALTER ROLE personal_backup LOGIN")
        return self

    def db_restart(self):
        self.pg.restart()
        self.reconnect()

    def db_crash(self):
        self.pg.crash()
        self.reconnect()

    def reconnect(self):
        try:
            self.admin.close()
        except Exception:
            pass
        self.admin = self.pg.connect()

    def health(self):
        return health(self.pg.name, self.source / "scripts" / "daily-health.sh")

    def log_cause(self, name):
        path = self.run_dir / name
        lines = [l for l in path.read_text(errors="replace").splitlines() if l.startswith("CAUSE ")] if path.exists() else []
        return lines[-1][6:] if lines else None

    def close(self):
        for proc in self.extra:
            try:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(10)
            except Exception:
                pass
        super().close()
        snapshots = [r for r in getattr(self, "resources", []) if r.startswith(self.pg.volume + "-pre")]
        for kind, names in (("network", self.networks), ("volume", snapshots)):
            for name in names:          # exactly this case's own; a leftover volume fails the scoped inventory
                subprocess.run(["docker", kind, "rm", name], capture_output=True, timeout=60)
        self.networks = []


# -- helpers -------------------------------------------------------------------------------------------------------
def wall_sleep(seconds, clock=time.time, pause=time.sleep):
    """Wait until the wall clock has advanced this far. Due times are wall-clock times, and WSL keeps stepping that clock
    back, so one long time.sleep() ends early by it (attended A7, 26 December 2026: 9 s early after 6 minutes)."""
    end = clock() + seconds
    while (left := end - clock()) > 0:
        pause(min(left, 1.0))


def sleep_until(instant):
    wall_sleep((instant - datetime.now(IST)).total_seconds())


def slots(env, pid):
    return env.q("SELECT s.state,s.due,s.attempts,s.chat,s.message FROM beta.slot s JOIN beta.occurrence o "
                 "ON o.id=s.occurrence WHERE o.rule=%s ORDER BY s.due,s.id", (pid,))


def delivered_once(env, pid, t):
    """One message, and its row settled. The worker commits the outcome after the send, which can take a while on a busy disk."""
    until = time.monotonic() + 30
    while [r[0] for r in slots(env, pid)] == ["sending"] and time.monotonic() < until:
        time.sleep(0.5)
    time.sleep(3)                                                    # a second message would come now
    count, states = c.sent_count(env, t), [r[0] for r in slots(env, pid)]
    check(count == 1 and states == ["sent"], f"delivered {count} times; rows {states}")


def wait_delivery(env, mark, text, timeout):
    return env.api.wait_for(mark, lambda e: e["method"] == "sendMessage" and text in e["body"].get("text", ""), timeout)


def deliveries(env, text):
    return len([x for x in env.api.sent_texts() if text in x])


def wait_exit(proc, timeout=40):
    try:
        return proc.wait(timeout)
    except subprocess.TimeoutExpired:
        return None


def sent_outcome(env, chat, message):
    return env.q("SELECT count(*) FROM beta.journal_delivery_outcome WHERE outcome='sent' AND chat=%s AND message=%s",
                 (chat, message))[0][0]


def rule_rows(env, pid):
    return [list(map(str, r)) for r in env.q(
        "SELECT p.state,p.revision,o.starts,o.enabled,s.state,s.due,s.attempts FROM beta.proposal p "
        "JOIN beta.occurrence o ON o.rule=p.id JOIN beta.slot s ON s.occurrence=o.id WHERE p.id=%s ORDER BY s.due",
        (pid,))]


# -- cases ---------------------------------------------------------------------------------------------------------
def laptop_deploy(env):
    """Clean-checkout install and start: the pinned migration chain from the export, the worker running from the
    export, daily-health.sh readback, one real delivery bound to its slot and journal outcome, no duplicate."""
    check(env.pg.applied == 56, f"{env.pg.applied} migrations applied from the clean checkout, expected 56")
    check(Path(os.readlink(f"/proc/{env.proc.pid}/cwd")) == env.source, "worker is not running from the clean checkout")
    h = env.health()
    check(h["enabled"] and h["poller"] and h["worker"] and h["uncertain"] == 0 and h["ui_unsettled"] == 0,
          f"health after start: {h}")
    check(catalog(env.pg.name)["chain_markers"], "the release, Gregorian and lunar chain objects are not all present")
    c.bind(env)
    c.reminder_delivery(env)      # REM-08 / OPS-01: one delivery, slot 'sent' bound to the message, journal 'sent'
    after = env.health()
    check(after["pending"] == 0 and after["uncertain"] == 0 and after["worker"], f"health after delivery: {after}")
    env.shared["deploy"] = dict(revision=env.shared.get("revision"), migrations=env.pg.applied, health=after)


def reboot_recovery(env):
    """Host reboot: worker SIGKILLed and the database container restarted on its volume at the same time. State,
    catalog and journal are intact, no ownership survives, and the restarted worker delivers the reminder that was
    scheduled before the reboot exactly once."""
    t = tag()
    due = c.next_minute_due(100)
    pid, _ = c.approve(env, f"Schedule L3 reboot {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    before = dict(rule=rule_rows(env, pid), ops=c.journal_operations(env), catalog=catalog(env.pg.name),
                  books=c.bookkeeping(env))
    check(before["rule"] and before["rule"][0][4] == "pending", f"rule before reboot: {before['rule']}")
    env.kill_worker()
    env.db_restart()
    after = dict(rule=rule_rows(env, pid), ops=c.journal_operations(env), catalog=catalog(env.pg.name),
                 books=c.bookkeeping(env))
    for key in ("rule", "ops", "catalog"):
        check(after[key] == before[key], f"{key} changed across the reboot: {before[key]!r} -> {after[key]!r}")
    for table in ("slot", "attempt", "journal_delivery_reservation", "journal_delivery_outcome", "journal_operation"):
        check(after["books"][table] == before["books"][table], f"beta.{table} changed across the reboot")
    h = env.health()
    check(not h["poller"] and not h["worker"], f"ownership survived the reboot: {h}")
    check(c.sent_count(env, t) == 0, "delivered before the worker came back")
    check((due - datetime.now(IST)).total_seconds() > 10, "reboot took too long for the scheduled due time")
    mark = env.api.mark()
    env._t0 = time.time()
    env.start_worker()
    env.wait_ready()
    got = wait_delivery(env, mark, f"L3 reboot {t} · ", (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder not delivered after the reboot; log: " + env.worker_log(tail=600))
    time.sleep(8)
    check(c.sent_count(env, t) == 1, f"delivered {c.sent_count(env, t)} times")
    rows = slots(env, pid)
    check([r[0] for r in rows] == ["sent"] and rows[0][2] == 1, f"slot after reboot: {rows}")
    check(sent_outcome(env, rows[0][3], rows[0][4]) == 1, "no journal 'sent' outcome for the delivered message")
    h = env.health()
    check(h["poller"] and h["worker"] and h["uncertain"] == 0 and env.proc.poll() is None, f"health: {h}")
    env.shared["reboot"] = dict(journal_operations=after["ops"], delivered=1)


def persistent_database(env):
    """Data and schema survive an unclean database crash under a running worker (which stops fail-closed) and a clean
    restart: identical catalog, row digests and sequences; the named volume is the data directory; the restarted
    worker serves the rules created before."""
    t = tag()
    daily, _ = c.approve(env, f"Schedule L3 keep {t} every day at 6:30 AM; none")
    once, _ = c.approve(env, f"Schedule L3 once {t} tomorrow at 6 AM; 15 minutes before and at start")
    check(("volume", env.pg.volume, "/var/lib/postgresql/data") in env.pg.data_mounts(), "data is not on the named volume")
    env.db_crash()
    code = wait_exit(env.proc, 60)
    check(code not in (None, 0), f"worker did not stop fail-closed when the database crashed (exit {code})")
    cause = env.worker_cause()
    first = database_state(env.pg.name)
    env.db_restart()
    second = database_state(env.pg.name)
    check(first == second, "database changed across a clean restart: " + json.dumps(
        {k: first[k] != second[k] for k in first}))
    check(first["catalog"]["chain_markers"], "migration chain objects missing after restart")
    for pid in (daily, once):
        check(c.rule(env, pid)[0] == "active", f"rule {pid} not active after restart")
    check(len(slots(env, once)) == 2, "the two reminder slots did not persist")
    env.restart(kill=False)
    listing = c.say(env, "/rules")
    check(any(f"L3 keep {t}" in x for x in c.texts(listing)) and any(f"L3 once {t}" in x for x in c.texts(listing)),
          "rules created before the restart are not listed: %r" % c.texts(listing))
    h = env.health()
    check(h["poller"] and h["worker"] and h["uncertain"] == 0, f"health: {h}")
    env.shared["persistence"] = dict(crash_exit=code, crash_cause=(cause or "").split(":")[0], **summarize(first))


def missed_reminders(env):
    """Worker down across two due reminders of one rule (6 minutes before, at start). Product policy (beta.claim with
    authority.lookback = 5 minutes): a reminder overdue by more than the lookback is cancelled and never sent; one
    within it is sent late, exactly once. While the worker is down, daily-health.sh reports the overdue reminder."""
    t = tag()
    start = c.next_minute_due(55) + timedelta(minutes=6)
    pid, _ = c.approve(env, f"Schedule L3 missed {t} on {start:%Y-%m-%d} at {start:%H:%M}; 6 minutes before and at start")
    rows = slots(env, pid)
    early, late = start - timedelta(minutes=6), start
    check([(r[0], r[1].astimezone(IST)) for r in rows] == [("pending", early), ("pending", late)], f"slots: {rows}")
    check((early - datetime.now(IST)).total_seconds() > 10, "no time left to stop the worker before the first reminder")
    env.kill_worker()
    sleep_until(early + timedelta(seconds=25))
    report = env.health()
    check(not report["worker"] and report["pending"] >= 1 and report["oldest_due_seconds"] >= 20,
          f"health does not report the overdue reminder while the worker is down: {report}")
    sleep_until(late + timedelta(seconds=40))
    mark = env.api.mark()
    env._t0 = time.time()
    env.start_worker()
    env.wait_ready()
    got = wait_delivery(env, mark, f"L3 missed {t} · ", 60)
    check(got, "the reminder within the lookback was not delivered; log: " + env.worker_log(tail=600))
    time.sleep(8)
    check(deliveries(env, f"L3 missed {t} · ") == 1, f"delivered {deliveries(env, f'L3 missed {t} · ')} times")
    rows = slots(env, pid)
    check([(r[0], r[2]) for r in rows] == [("cancelled", 0), ("sent", 1)], f"slots after restart: {rows}")
    check(sent_outcome(env, rows[1][3], rows[1][4]) == 1, "no journal 'sent' outcome for the late delivery")
    h = env.health()
    check(h["pending"] == 0 and h["uncertain"] == 0 and h["worker"], f"health after restart: {h}")
    late_by = (got["t"] - late.timestamp())
    env.shared["missed"] = dict(report_while_down={k: report[k] for k in ("worker", "pending", "oldest_due_seconds")},
                                cancelled_overdue_seconds=int((late - early).total_seconds()) + 40,
                                delivered_late_seconds=round(late_by, 1))


def duplicate_worker(env):
    """A second worker with the same configuration, started once while idle and once seconds before a reminder is
    due, is refused before any Telegram call; the first worker keeps ownership and delivers exactly once."""
    t = tag()
    due = c.next_minute_due(75)
    pid, _ = c.approve(env, f"Schedule L3 twin {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    first, causes = env.proc, []
    for n, when in ((1, None), (2, due - timedelta(seconds=3))):
        if when:
            sleep_until(when)
        getme = env.api.last_getme
        dup = env.spawn_worker(f"duplicate{n}.log")
        env.extra.append(dup)
        code = wait_exit(dup, 60)
        check(code not in (None, 0), f"duplicate worker {n} was not refused (exit {code})")
        causes.append((env.log_cause(f"duplicate{n}.log") or "").split(":")[0])
        check(first.poll() is None, f"the first worker stopped after duplicate {n}")
        check(env.api.last_getme == getme, f"duplicate worker {n} reached the Bot API")
        h = env.health()
        check(h["poller"] and h["worker"], f"ownership lost after duplicate {n}: {h}")
    got = wait_delivery(env, 0, f"L3 twin {t} · ", (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder not delivered by the owning worker")
    time.sleep(8)
    check(c.sent_count(env, t) == 1, f"delivered {c.sent_count(env, t)} times")
    rows = slots(env, pid)
    check([(r[0], r[2]) for r in rows] == [("sent", 1)], f"slot: {rows}")
    check(env.q("SELECT count(*) FROM beta.attempt a JOIN beta.slot s ON s.id=a.slot_id JOIN beta.occurrence o "
                "ON o.id=s.occurrence WHERE o.rule=%s", (pid,))[0][0] <= 1, "more than one recorded attempt")
    reply = c.say(env, "/help")    # the owning worker still serves commands (a past once rule is no longer listed)
    check(c.texts(reply) and "Schedule" in c.texts(reply)[0] and first.poll() is None, "first worker stopped serving")
    env.shared["duplicate"] = dict(refusals=causes)


def backup_restore(env):
    """Parked database (worker stopped, STOP present) backed up with the daily-backup payload, sealed to a throwaway
    recipient, then restored by the release `verify_restore` into a networkless tmpfs scratch: every beta table's rows,
    the sequences and the cutover baseline history equal the capture; the scratch is removed."""
    t = tag()
    c.approve(env, f"Schedule L3 backup {t} every day at 7:15 AM; 10 minutes before")
    c.reminder_delivery(env)     # a sent slot, attempt and journal outcome are part of the archive
    env.stop_worker()
    operator = private_dir(env.run_dir / "operator")
    stg.private_file(operator / "STOP", b"")
    before = scoped_inventory()["restore_scratches"]
    result = backup_and_verify(env.pg.name, env.run_dir / "backup", operator, payload_backup, stg.REVISION,
                               throwaway_recipient(env.run_dir / "recipient"))
    check(result["tables"] > 50 and result["rows"] > 0, f"implausible inventory: {result}")
    check(scoped_inventory()["restore_scratches"] == before, "the restore scratch was not removed")
    env.shared["backup"] = {k: result[k] for k in ("archive_sha256", "tables", "rows", "inventory_equal",
                                                   "history_equal")}


RESTORE_IMAGE = "sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f"   # daily-restore.sh pin


def plain_recipient(directory):
    """A synthetic CMS recipient whose key has no passphrase: daily-restore.sh passes none to openssl."""
    d = private_dir(directory)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(d / "recovery.pem"),
                    "-out", str(d / "recipient.pem"), "-subj", "/CN=l3test-daily-restore", "-days", "2"],
                   check=True, capture_output=True, timeout=60)
    for name in ("recovery.pem", "recipient.pem"):
        os.chmod(d / name, 0o600)
    return d / "recipient.pem", d / "recovery.pem"


def release_upgrade(env):
    """The parked e0035 database reaches this revision with the release tool's own steps: archive, rehearsal on a
    disposable restore, then `migrate`. The real worker then lists and delivers for a rule approved before it."""
    R = rehearse_module()
    t = tag()
    c.approve(env, f"Schedule L3 upgrade {t} every day at 7:20 AM; 10 minutes before")
    c.reminder_delivery(env)     # the archived state has a sent slot, attempt and journal outcome
    env.stop_worker()
    work = private_dir(env.run_dir / "upgrade")
    stopped = private_dir(work / "operator")
    stg.private_file(stopped / "STOP", b"")
    certificate, key, passphrase = throwaway_recipient(work / "recipient")
    spool = private_dir(work / "spool")
    live = R["reader"](env.pg.name, "personal_backup")
    stage = R["STAGES"][1]
    check(live(stage.schema) == "t", "the installed database is not at e0035")
    columns, fingerprints, sequences = before = R["inventory"](live)
    pin = sha256(certificate.read_bytes()).hexdigest()
    digest = json.loads(payload_backup(env.pg.name, spool, certificate, pin).decode().strip().splitlines()[-1])[
        "ciphertext_sha256"]
    container = subprocess.run(["docker", "inspect", "-f", "{{.Id}}", env.pg.name], capture_output=True, text=True,
                               check=True).stdout.strip()
    record = canonical(dict(scope=stage.capture, revision="0" * 40, container=container, archive_sha256=digest,
                            captured_ns=time.time_ns(), columns=columns, fingerprints=fingerprints,
                            sequences=sequences, baseline=json.loads(live("SELECT beta.cutover_baseline();"))))
    stg.private_file(spool / f"{digest}.capture.json", record)
    now, chain = int(time.time()), stage.chain(REPO)
    plan = dict(scope=stage.rehearsal, revision="0" * 40, opens=now - 1, expires=now + 1800, container=container,
                operator_root=str(stopped), archive_root=str(spool), archive_sha256=digest,
                capture_sha256=sha256(record).hexdigest(), recipient_pem=str(certificate), recipient_sha256=pin,
                recovery_key=str(key), recovery_key_sha256=sha256(key.read_bytes()).hexdigest())
    env.admin.close()            # migrate refuses while any client session is connected
    previous = os.umask(0o077)
    # Only the production container's compose identity is replaced; every other check of `migrate` runs.
    namespace = R["migrate"].__globals__
    parked = namespace["parked_container"]
    namespace["parked_container"] = lambda value: check(value == container, "container identity")
    try:
        rehearsal = private_dir(work / "rehearsal")
        R["rehearse"](plan, chain, rehearsal, passphrase)
        result = rehearsal / "rehearsal.json"
        approved = dict(plan, scope=stage.migration, rehearsal=str(result),
                        rehearsal_sha256=sha256(result.read_bytes()).hexdigest())
        migrated = R["migrate"](approved, chain, private_dir(work / "migration"))
        try:
            R["migrate"](approved, chain, private_dir(work / "repeat"))
        except ValueError:
            pass
        else:
            raise Fail("a second migration of the upgraded database was not refused")
    finally:
        namespace["parked_container"] = parked
        os.umask(previous)
        env.admin = env.pg.connect()
    check(len(migrated["applied"]) == 3 and not migrated["changed_tables"], "upgrade changed existing rows")
    check(before[2].items() <= R["inventory"](live)[2].items(), "a sequence moved during the upgrade")
    check(catalog(env.pg.name)["chain_markers"], "the upgraded schema is not this revision's")
    kept = [n for (n,) in env.q("SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule "
                                "WHERE p.title=%s AND o.enabled", (f"L3 upgrade {t}",))]
    check(kept[0] > 0, "the rule approved before the upgrade lost its occurrences")
    env.start_worker()
    env.wait_ready()
    c.reminder_delivery(env)
    env.shared.update(rows=migrated["rows"], tables=migrated["tables"], applied=[n for n, _ in migrated["applied"]])


def session_factory(env, installed_stage, scope):
    """The disposable database as a parked installation. Returns the session script, its operator directory and a factory of
    approved sessions whose only replaced parts are the production identities and the owner's answers."""
    U = runpy.run_path(str(REPO / "scripts/upgrade-session.py"), run_name="l3_upgrade_session")
    U["render"].__globals__["changed_files"] = lambda *_: []     # the disposable approval names no real revision
    work, stage = private_dir(env.run_dir / "session"), env.stage
    operator, source = private_dir(work / "operator"), private_dir(work / "custody-source")
    stg.private_file(operator / "STOP", b"")
    stg.private_file(operator / "approval.json", stage.approval_raw)
    for name in ("journal.key", "personal_journal_attestor.key", "personal_operator.key"):
        stg.private_file(source / name, (stage.custody / name).read_bytes())
    for role in ("reviewer", "executor"):
        login = f"personal_cutover_{role}"
        stg.private_file(work / f"{login}.pgpass", f"db:5432:{pgmod.DB}:{login}:{stage.keys[login]}\n")
    certificate, key, passphrase = throwaway_recipient(work / "recipient")
    R, network = rehearse_module(), env.pg.name + "-net"
    installed = work / "installed.json"
    stg.private_file(installed, canonical(dict(
        scope=R["STAGES"][installed_stage].migration, changed_tables=[], defaults_violations=0, unvalidated_constraints=0,
        router_attaches=True, schema_complete=True, applied=[[n, pin] for n, pin, _ in R["STAGES"][installed_stage].chain(REPO)])))
    container = env.pg.docker("inspect", "-f", "{{.Id}}", env.pg.name).strip()
    env.pg.docker("network", "create", "--internal", network)
    env.networks.append(network)
    env.pg.docker("network", "connect", "--alias", "db", network, env.pg.name)
    env.admin.close()

    def session(n, custody=source):
        target = dict(
            container=container, volume=env.pg.volume, snapshot=f"{env.pg.volume}-pre{n}", network=network,
            operator_root=str(operator), journal=str(stage.journal), tip=str(stage.tip), receipts=str(stage.receipts),
            custody_source=str(custody), reviewer_passfile=str(work / "personal_cutover_reviewer.pgpass"),
            executor_passfile=str(work / "personal_cutover_executor.pgpass"), bootstrap=str(source / "journal.key"),
            migration=str(installed), recipient_pem=str(certificate), recipient_sha256=sha256(certificate.read_bytes()).hexdigest(),
            recovery_key=str(key), recovery_key_sha256=sha256(key.read_bytes()).hexdigest(),
            work=str(work / f"run-{n}"), renewal=str(work / f"renewal-{n}"))
        env.resources += [target["snapshot"], target["snapshot"] + "_failed"]
        plan = work / f"plan-{n}.json"
        raw = U["render"](target, 2, scope=U[scope])
        stg.private_file(plan, raw)
        digest, prompts = sha256(raw).hexdigest(), []

        def answer(prompt):
            prompts.append(prompt.rsplit("Type ", 1)[1].split()[0])
            return prompts[-1]

        s = U["Session"](U["approved"](plan, digest), digest, ask=answer, unlock=lambda: passphrase, out=lambda *a, **k: None)
        s.prompts = prompts
        if installed_stage < 2:       # without e0038_02 the database accepts only seven days
            s.cutover.__globals__["LENGTH"] = 7 * 86400
        # Only the production identities are replaced: the container labels, the backup script's pins and the preflight.
        s.source_checks = lambda: None
        s.R["capture"].__globals__.update(
            parked_container=lambda value: check(value == container, "container identity"),
            backup=lambda _repo, name, spool, cert, pin: payload_backup(name, spool, cert, pin))
        s.R["parked_container"] = s.R["capture"].__globals__["parked_container"]
        return s

    return U, R, operator, container, session


def resume_worker(env, done, approval):
    """Start the real worker under the parked release. It runs on this host, so its launch names host paths; every other
    byte is the session's own."""
    stage, opens = env.stage, json.loads(approval)["start"]
    env.reconnect()
    (stage.root / "approval.json").write_bytes(approval)
    launch = done.launch(approval, str(stage.journal), str(stage.tip), str(stage.receipts))
    (stage.custody / "launch.json").write_bytes(launch)
    stage.launch_sha = sha256(launch).hexdigest()
    env.release = (done.plan["revision"], done.plan["host"])
    while time.time() < opens + 2:
        time.sleep(0.5)
    env.boot()


def upgrade_session(env):
    """scripts/upgrade-session.py end to end on a disposable e0035 database: a migration that fails after its first file,
    `rollback` to the snapshot, then a complete session (archive, restore proofs, rehearsal, snapshot, migration, journaled
    cutover, parking). The real worker then delivers under the renewed seven-day approval."""
    stage = env.stage
    c.approve(env, f"Schedule L3 session {tag()} every day at 7:20 AM; 10 minutes before")
    c.reminder_delivery(env)
    env.stop_worker()
    U, R, operator, container, session = session_factory(env, 0, "SCOPE")
    previous = os.umask(0o077)
    try:
        live = R["reader"](container, "personal_backup")
        before, head = R["inventory"](live), (stage.tip / "head.json").read_bytes()
        failing = session(1)
        real = failing.R["migrate"]

        def broken(plan, chain, output):   # the second file fails after the first has committed
            return real(plan, [chain[0], (chain[1][0], chain[1][1], b"SELECT 1/0;"), chain[2]], output)

        failing.R["migrate"] = broken
        namespace = real.__globals__
        accept, namespace["read_rehearsal"] = namespace["read_rehearsal"], lambda plan, chain: None
        try:
            failing.execute()
        except RuntimeError as exc:
            check("1 earlier files are committed" in str(exc), f"unexpected migration failure: {exc}")
        else:
            raise Fail("the broken migration was not refused")
        finally:
            namespace["read_rehearsal"] = accept
        check(R["inventory"](live) != before, "the partial migration left no trace, so rollback proves nothing")
        try:
            failing.execute()
        except U["Stop"] as exc:
            check("rollback" in str(exc), str(exc))
        else:
            raise Fail("a failed migration was repeated")
        helper, faults = failing.helper, ["cp -a /from", "find /to"]

        def interrupted(script, *mounts):   # stop once during the copy that is kept, then once during the restore
            if faults and script.startswith(faults[0]):
                faults.pop(0)
                raise KeyboardInterrupt
            return helper(script, *mounts)

        failing.helper = interrupted
        for _ in range(2):
            try:
                failing.rollback()
            except KeyboardInterrupt:
                pass
            try:
                failing.execute()
            except U["Stop"] as exc:
                check("rollback was interrupted" in str(exc), str(exc))
            else:
                raise Fail("the session continued on an interrupted rollback")
        failing.rollback()
        check(not faults, "the rollback faults did not happen")
        check(not failing.running(), "rollback left the database running")
        failing.lock.close()
        env.pg.docker("start", container)
        env.pg.wait_ready()
        check(R["inventory"](live) == before and (stage.tip / "head.json").read_bytes() == head,
              "rollback did not restore the database, or the journal moved")

        done = session(2)
        done.cutover.__globals__["LEAD"] = 90
        tool, crash = done.cutover_tool, []

        def crashing(action, *extra):       # the driver dies right after this action took effect
            out = tool(action, *extra)
            if action in crash:
                crash.remove(action)
                raise KeyboardInterrupt
            return out

        done.cutover_tool = crashing
        for crash[:], expired in ((["plan"], False), (["prepare"], True), (["prepare"], False), (["commit"], False)):
            try:
                done.execute()
            except KeyboardInterrupt:
                pass
            else:
                raise Fail("the cutover fault did not happen")
            if expired:                     # resuming must cancel this operation and prepare a new one
                done.state["cutover"]["expires"] = 0
        done.execute()
        check(done.state["done"] == U["ORDER"] and done.prompts == ["migrate", "cutover", "cutover"], f"steps {done.state['done']}")
        check((operator / "STOP").exists(), "the session removed STOP")
        try:
            done.rollback()
        except U["Stop"] as exc:
            check("the cutover started" in str(exc), str(exc))
        else:
            raise Fail("rollback was allowed after the cutover")
        renewal = Path(done.t["renewal"])
        check(sorted(p.name for p in (renewal / "review").iterdir()) == ["cutover-plan.json", "next-approval.json",
              "restore-review.json"], "secret copies remain in the review directory")
        from . import l3attended
        config, _ = l3attended.load_config(done.work / "l3-config.json")
        launch = (renewal / "launch-custody/launch.json").read_bytes()
        check(config["custody_sha256"] == sha256(launch).hexdigest(), "the Level 3 configuration binds another launch")
        approval = (operator / "approval.json").read_bytes()
        check(json.loads(approval)["end"] - json.loads(approval)["start"] == 7 * 86400, "the approval is not seven days")
    finally:
        os.umask(previous)
    resume_worker(env, done, approval)
    c.reminder_delivery(env)
    env.shared["session"] = dict(rows=done.result("MIGRATE")["rows"], applied=done.result("MIGRATE")["applied"],
                                 rolled_back=True, steps=len(done.state["done"]))


def new_device_number(stage):
    """Leave the journal as a WSL restart does: signed stamps under another device number, everything else unchanged."""
    from dincharya import segmented_journal as sj
    key = (stage.custody / "journal.key").read_bytes()
    manifest, _ = sj._read_manifest(stage.journal, key)
    for stamp in [entry["stamp"] for entry in manifest["segments"]] + [manifest["index_stamp"]]:
        stamp[0] += 32
    sj._write_manifest(stage.journal, key, manifest)
    return manifest["index_stamp"][0]


def m7_upgrade(env):
    """M6 to M7, preserving existing Done marks."""
    optional_upgrade(env, 7, ("routine", "routine_schedule", "routine_record"))


def m8_upgrade(env):
    """M7 to M8, preserving an enabled routine through rollback and a second attempt."""
    optional_upgrade(env, 8, ("bill", "bill_schedule", "bill_payment"))


def m9_upgrade(env):
    """M8 to M9 with a recorded payment, a morning notice and a reflection opt-in."""
    optional_upgrade(env, 9, ("reflection_question", "reflection_setting"))


def m10_upgrade(env):
    """M9 to M10 in one step of four files, with a reflection question, a payment and a counted routine."""
    optional_upgrade(env, 10, ("adhyayan.card", "adhyayan.card_attempt", "routine_step_list"))


def poll_upgrade(env):
    """Milestone 10 to R1. The last message before the upgrade was never confirmed to Telegram, and the numbers then start lower."""
    optional_upgrade(env, 11, ("poll_receipt",))


def m11_upgrade(env):
    """Milestone 10 to M11 in one session of two files, as on the laptop: everything that R1's own upgrade checks, and the observer reads."""
    optional_upgrade(env, 12, ("poll_receipt",), "M10_M11_SCOPE", installed=9)


def r1_m11_upgrade(env):
    """R1 to M11. The one file adds no table, and the observer reads afterwards."""
    optional_upgrade(env, 12, (), "M11_SCOPE")


def m12_upgrade(env):
    """Milestone 11 to 12: every file of its manifest. Afterwards the app reads, makes a schedule and cancels it."""
    from . import actions, notify
    optional_upgrade(env, 13, ("app_action", "app_card", "phone_choice", "phone_receipt"), "M12_SCOPE", installed=12)
    rule = actions.make(env, f"From the app {actions.tag()}", "02:17")
    shown = actions.done(actions.act(env, "schedule.cancel", dict(schedule_id=rule, revision=1)))
    actions.done(actions.confirm(env, shown), "saved")
    notify.phone_rows(env)


def optional_upgrade(env, milestone, tables, scope=None, installed=None):
    """A disposable database with learning on, one reminder that was closed with Done and a
    pending one. A failure right after the file and a rollback, then the complete session. Afterwards the pending reminder arrives
    once, routines can be switched on beside learning, and the Done from before the upgrade counts."""
    from . import arogya, companion, study, ux
    poll = "poll_receipt" in tables
    stage, t = env.stage, tag()
    entry = study.ask(env, "/settings study on")
    c.press(env, *study.button(entry, "pref/yes/"))
    gid = study.make(env, f"Kept {t}", "First topic")
    title, done_pid = companion.make(env, "Walk", 5)
    companion.pressed(env, companion.remind(env, title, done_pid), "Done", "Done.")
    if milestone >= 8:
        arogya.switch(env)
        arogya.track(env, "Walk", 3, f"Done on this reminder counts: {title}")
    if milestone >= 9:
        from . import vittiya
        vittiya.switch(env)
        vittiya.link(env, "Walk")
        ux.ask(env, "Paid walk bill 42", "Saved:", "₹42")
        env.admin.execute("INSERT INTO beta.daily_notice(epoch,kind,day,due,started_at,message) "
                          "SELECT epoch,'morning',current_date-3,now(),now(),123456 FROM beta.authority")
    if milestone >= 10:
        from . import cards, chintan
        chintan.confirm(env, "add What went well today?")
    if poll:
        preview = study.ask(env, f"/card First topic | {cards.QUESTION} | {cards.ANSWER}", cards.QUESTION)
        ux.tap(env, preview, "Save")
        ux.tap(env, ux.ask(env, "/steps Walk | Pack bag", "Save your steps"), "Save")
    if milestone == 10:
        ux.ask(env, "/yesterday", "unavailable")             # this release's program on the earlier schema
        study.ask(env, "/recall First topic", "unavailable")
    due = c.next_minute_due(260)
    pid, _ = c.approve(env, f"Schedule L3 upgrade M{milestone} {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    last = None
    if poll:
        mark = env.api.mark()
        with env.api.cond:
            env.api.user_send("/tomorrow")
            last = json.loads(json.dumps(env.api.updates[-1]))
        c.settle(env, mark)
        time.sleep(2)
    env.kill_worker()
    arogya.move(env, "rule", done_pid, datetime.now(IST).replace(hour=0, minute=0, second=7, microsecond=0))     # the event is today
    scope = scope or ("R1_SCOPE" if poll else f"M{milestone}_SCOPE")
    U, R, operator, container, session = session_factory(env, milestone - 2 if installed is None else installed, scope)
    previous = os.umask(0o077)
    try:
        live = R["reader"](container, "personal_backup")
        before, step = R["inventory"](live), R["STAGES"][U["STAGE"][U[scope]]]
        failing = session(1)
        real = failing.R["migrate"]
        failing.R["migrate"] = lambda plan, chain, output: real(plan, [*chain, (*chain[0][:2], b"SELECT 1/0;")], output)
        namespace = real.__globals__
        accept, namespace["read_rehearsal"] = namespace["read_rehearsal"], lambda plan, chain: None
        try:
            failing.execute()
        except RuntimeError as exc:
            check(f"{len(step.chain(REPO))} earlier files are committed" in str(exc), f"unexpected migration failure: {exc}")
        else:
            raise Fail("the broken migration was not refused")
        finally:
            namespace["read_rehearsal"] = accept
        check(not tables or tables[0] in R["inventory"](live)[1], "the file left no trace, so rollback proves nothing")
        check(live(step.result) == "t", "the schema is not complete before the rollback")
        failing.rollback()
        failing.lock.close()
        env.pg.docker("start", container)
        env.pg.wait_ready()
        check(R["inventory"](live) == before and live(step.schema) == "t", "rollback did not restore the database")
        done = session(2)
        done.cutover.__globals__["LEAD"] = 45
        done.execute()
        after = R["inventory"](live)
        # e0044 adds nullable notice columns. Compare each pre-existing column, including earlier morning deliveries.
        previous_rows = R["parse_fingerprints"](live(R["SETTINGS"] + R["fingerprint_sql"](before[0])))
        check(all(previous_rows[name] == before[1][name] for name in before[1] if not name.startswith("cutover_")), "existing rows changed")
        check(all(after[1][name][0] == 0 for name in tables), "the new tables do not start empty")
        approval = (operator / "approval.json").read_bytes()
    finally:
        os.umask(previous)
    mark = env.api.mark()
    if last:
        env.api.updates[:], env.api.next_update, env.api.ahead = [last], last["update_id"] - 200, 30      # and a slow laptop clock
    env._t0 = time.time()
    resume_worker(env, done, approval)
    if last:
        from . import reliability
        reliability.idle(env)                       # the numbers restart only after a week, when the last message is long confirmed
        env.api.user_send("/yesterday")
    got = wait_delivery(env, mark, f"L3 upgrade M{milestone} {t} · ", (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder not delivered after the upgrade; log: " + env.worker_log(tail=600))
    delivered_once(env, pid, t)
    if scope in ("M11_SCOPE", "M12_SCOPE"):
        from . import api
        ux.ask(env, "/bills", "1 paid", "₹42")
        ux.ask(env, "/chintan", "What went well today?")
        ux.ask(env, "/arogya", "Walk: 1 of 3 days")
        ux.ask(env, "/yesterday", "Yesterday", "IST")
        api.after_upgrade(env, title)
        return
    if poll:
        sent = env.api.sent_texts(mark)
        check(sum(x.startswith("Yesterday") for x in sent) == 1 and not any("Tomorrow" in x or "I was off" in x for x in sent), f"{sent}")
        env.api.ahead = 0
        ux.ask(env, "/bills", "1 paid", "₹42")
        ux.ask(env, "/chintan", "What went well today?")
        ux.ask(env, "/arogya", "Walk: 1 of 3 days")
        ux.ask(env, "/steps Walk", "1. Pack bag")
        study.ask(env, "/recall First topic", cards.QUESTION)
        reliability.idle_cursor(env)
        delivered_once(env, pid, t)
        if milestone == 12:
            from . import api
            api.after_upgrade(env, title)
        return
    if milestone == 10:
        from . import cards
        ux.ask(env, "/bills", "1 paid", "₹42")
        ux.ask(env, "/chintan", "What went well today?")
        ux.ask(env, "/arogya", "Walk: 1 of 3 days")
        ux.ask(env, "/yesterday", "Yesterday", "IST")
        study.ask(env, "/recall First topic", "No cards yet")
        preview = study.ask(env, f"/card First topic | {cards.QUESTION} | {cards.ANSWER}", cards.QUESTION)
        check(any("Card saved." in line for line in c.texts(ux.tap(env, preview, "Save"))), "the card was not saved")
        front = study.ask(env, "/recall First topic", cards.QUESTION)
        check(any(cards.ANSWER in line for line in c.texts(ux.tap(env, front, "Reveal"))), "the answer was not shown")
        records = env.q("SELECT * FROM beta.routine_record ORDER BY id")
        ux.ask(env, "/steps Walk", "No steps")
        preview = ux.ask(env, "/steps Walk | Pack bag | चाबी २", "Save your steps")
        check("Steps saved." in c.texts(ux.tap(env, preview, "Save")), "the steps were not saved")
        ux.ask(env, "/steps Walk", "1. Pack bag", "2. चाबी २")
        check(env.q("SELECT * FROM beta.routine_record ORDER BY id") == records, "saving steps changed the routine's records")
        return
    if milestone == 9:
        from . import chintan
        ux.ask(env, "/bills", "1 paid", "₹42")
        ux.ask(env, "/chintan", "off")
        chintan.confirm(env, "add What went well today?")
        ux.ask(env, "/chintan", "What went well today?")
        return
    if milestone >= 8:
        from . import vittiya
        ux.ask(env, "/arogya", "Walk: 1 of 3 days")
        ux.ask(env, "/bills", "Bills are off.")
        vittiya.switch(env)
        vittiya.link(env, "Walk")
        ux.ask(env, "Paid walk bill 42", "Saved:", "₹42")
        ux.ask(env, "/bills", "1 paid")
        return
    study.ask(env, "/arogya", "Routines are off.")
    entry = study.ask(env, "/settings arogya on", "Routines: off → on.")
    c.press(env, *study.button(entry, "pref/yes/"))
    kept = f"Reading {ux.tag()}"          # a name has no digits
    entry = study.ask(env, f"Track {kept}, 3 times a week", f"Routine: {kept} · goal 3 days a week.")
    c.press(env, *study.button(entry, "ask/"))
    env.admin.execute("INSERT INTO beta.routine_schedule(rule,routine) SELECT %s,id FROM beta.routine WHERE name=%s", (done_pid, kept))
    study.ask(env, "/arogya", f"{kept}: 1 of 3 days")
    study.ask(env, f"did {kept} 20 minutes", f"Saved: {kept} · today · 20 min.")
    study.save(env, study.ask(env, "/done First topic 5 min"), "Report saved")
    check(len(study.events(env, gid)) == 1, "learning does not work after the upgrade")


def code_session(env):
    """The code-only release session on a current-schema database whose worker was killed with a reminder pending. The
    journal carries another device number twice (simulated in its signed stamps): before the session and before the worker
    starts under the new approval. An interrupted cutover resumes and the pending reminder arrives exactly once. The
    attended A3 to A5 steps themselves run only on the laptop; tests/test_journal_restart.py does a real remount."""
    stage, t = env.stage, tag()
    due = c.next_minute_due(200)
    pid, _ = c.approve(env, f"Schedule L3 code {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    env.kill_worker()
    env.db_restart()
    U, R, operator, container, session = session_factory(env, NEWEST, "CODE_SCOPE")
    new_device_number(stage)
    previous = os.umask(0o077)
    try:
        live = R["reader"](container, "personal_backup")
        before = R["inventory"](live)
        done = session(1)
        done.cutover.__globals__["LEAD"] = 60
        tool, crash = done.cutover_tool, ["commit"]

        def crashing(action, *extra):
            out = tool(action, *extra)
            if action in crash:
                crash.remove(action)
                raise KeyboardInterrupt
            return out

        done.cutover_tool = crashing
        try:
            done.execute()
        except KeyboardInterrupt:
            pass
        else:
            raise Fail("the cutover fault did not happen")
        done.execute()
        check(done.state["done"] == [name for name, _ in U["CODE_STEPS"]] and done.prompts == ["cutover"],
              f"steps {done.state['done']}, prompts {done.prompts}")
        check((operator / "STOP").exists(), "the session removed STOP")
        after = R["inventory"](live)
        moved = sorted(name for name in after[1] if after[1][name] != before[1][name])
        check(after[0] == before[0] and moved and all(name.startswith("cutover_") for name in moved),
              f"the session changed other data: {moved}")
        approval = (operator / "approval.json").read_bytes()
    finally:
        os.umask(previous)
    recorded, mark = new_device_number(stage), env.api.mark()
    env._t0 = time.time()
    resume_worker(env, done, approval)
    from dincharya import segmented_journal as sj
    manifest, _ = sj._read_manifest(stage.journal, (stage.custody / "journal.key").read_bytes())
    check(manifest["index_stamp"][0] == os.stat(stage.journal).st_dev != recorded, "the journal did not record the new device number")
    got = wait_delivery(env, mark, f"L3 code {t} · ", (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder not delivered after the restart; log: " + env.worker_log(tail=600))
    time.sleep(8)
    rows = slots(env, pid)
    check(c.sent_count(env, t) == 1 and [r[0] for r in rows] == ["sent"] and rows[0][2] == 1, f"slot after the restart: {rows}")
    env.shared["code_session"] = dict(steps=done.state["done"], changed_tables=moved, device_changes=2, delivered=1)


def weekly_restore(env, session, R, operator, container):
    """The weekly check of personal-operate.py on this parked database: every row comes back, a wrong passphrase fails, neither
    changes the database, and no disposable database stays."""
    O = runpy.run_path(str(REPO / "scripts/personal-operate.py"), run_name="l3_operate")
    config = json.loads((session.work / "l3-config.json").read_bytes())
    it = object.__new__(O["Installation"])
    it.db, it.root, it.release, it.config = container, operator, REPO, config
    it.work, it.tools = private_dir(env.run_dir / "weekly"), session.R
    live = R["reader"](container, "personal_backup")
    before, key = R["inventory"](live), session.pass_once().decode()
    rows, tables = it.restore_check(lambda: key, session.t["migration"])
    check(rows and tables == len(before[1]), f"the weekly check covered {rows} rows in {tables} tables")
    try:
        it.restore_check(lambda: "wrong", session.t["migration"])
    except Exception:
        pass
    else:
        raise Fail("a wrong passphrase passed the weekly check")
    left = env.pg.docker("ps", "-aq", "--filter", f"label={R['LABEL']}").strip()
    check(R["inventory"](live) == before and not left, "the weekly check changed the database or left a container")
    return dict(rows=rows, tables=tables)


def app_rows(env):
    """Rows of every kind from the app, as a backup finds them: saved, open and closed previews, and single dates changed, put back and changed again."""
    from . import actions, notify
    actions.one_date(env)
    actions.proof(env)
    day = actions.ahead(5)
    rule = actions.make(env, f"Kept {actions.tag()}", "01:47")
    for kind, fields in (("date.move", dict(starts=f"{day}T01:47:00+05:30", to=f"{day}T00:53:00+05:30")), ("date.restore", dict(starts=f"{day}T00:53:00+05:30")),
                         ("date.skip", dict(starts=f"{day}T01:47:00+05:30"))):
        actions.done(actions.confirm(env, actions.done(actions.act(env, kind, dict(schedule_id=rule, **fields)))), "saved")
    check(env.q("SELECT count(*) FROM beta.date_restore WHERE operation IS NOT NULL")[0][0] > 3 and env.q("SELECT count(*) FROM beta.app_card WHERE closed IS NULL") != [(0,)], "app rows")
    notify.phone_rows(env)


def renewal(env):
    """`personal-operate.py renew`: a second code-only session at the same revision, taking its custody from the first one's
    parked launch, with a held reminder and an unconfirmed reply. The worker then delivers under the second approval, and an archive is
    never reused. Between them the weekly restore check runs."""
    stage, t, h = env.stage, tag(), tag()
    app_rows(env)
    due = c.next_minute_due(400)
    pid, _ = c.approve(env, f"Schedule L3 renew {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    held, _ = c.approve(env, f"Schedule Held {h} tomorrow at 6:00 AM; at start")
    env.api.add_fault("deliver-kill", contains=f"Held {h} · ")        # a crash during the send: the hardest way to become held
    env.admin.execute("UPDATE beta.slot s SET due=now() FROM beta.occurrence o WHERE o.id=s.occurrence AND o.rule=%s", (held,))
    env.proc.wait(30)
    env.restart(kill=False)
    check(wait_delivery(env, 0, f"may not have arrived: Held {h}", 90), "the held reminder was not told")
    env.api.add_fault("drop", contains="")
    env.api.user_send("/today")
    time.sleep(5)
    check(env.proc.poll() is None and [r[0] for r in slots(env, held)] == ["uncertain"] and c.unsettled(env) == 1, "the bot did not go on")
    env.stop_worker()
    env.db_restart()
    U, R, operator, container, session = session_factory(env, NEWEST, "CODE_SCOPE")
    previous, approvals, archives = os.umask(0o077), [], []
    try:
        custody = {}
        for n in (1, 2):
            done = session(n, **custody)
            done.cutover.__globals__["LEAD"] = 45
            done.execute()
            check(done.state["done"] == [name for name, _ in U["CODE_STEPS"]] and (operator / "STOP").exists(), f"session {n}")
            approvals.append((operator / "approval.json").read_bytes())
            archives.append(done.result("NEW-BACKUP")["archive"]["archive_sha256"])
            custody = dict(custody=Path(done.t["renewal"]) / "launch-custody")
    finally:
        os.umask(previous)
    first, second = (json.loads(a) for a in approvals)
    check(first["revision"] == second["revision"] and second["start"] > first["start"]
          and second["end"] - second["start"] == 35 * 86400 and archives[0] != archives[1], "the second approval is not a fresh 35 days")
    restores = weekly_restore(env, done, R, operator, container)
    mark = env.api.mark()
    env._t0 = time.time()
    resume_worker(env, done, approvals[1])
    check(wait_delivery(env, mark, f"L3 renew {t} · ", (due - datetime.now(IST)).total_seconds() + 90),
          "reminder not delivered after the renewal; log: " + env.worker_log(tail=600))
    delivered_once(env, pid, t)
    check([r[0] for r in slots(env, held)] == ["uncertain"] and c.sent_count(env, h) == 1, "the held reminder changed or was sent again")
    env.shared["renewal"] = dict(sessions=2, delivered=1, weekly_restore=restores)


def daily_restore(env):
    """BL-16: the release scripts/daily-restore.sh restores a current-schema archive (the daily-backup payload,
    sealed to a throwaway recipient) into a new labelled, networkless, tmpfs-only PG17 target. It creates every
    archive role, fences only through the e0034 validated wrapper bound to the archive digest, and leaves authority
    disabled with clean pre- and post-fence validation. The target is removed."""
    t = tag()
    app_rows(env)
    c.approve(env, f"Schedule L3 restore {t} every day at 7:20 AM; 10 minutes before")
    c.reminder_delivery(env)     # a sent slot, attempt and journal outcome are part of the archive
    env.stop_worker()
    work = private_dir(env.run_dir / "daily-restore")
    certificate, key = plain_recipient(work / "recipient")
    spool = private_dir(work / "spool")
    out = payload_backup(env.pg.name, spool, certificate, sha256(certificate.read_bytes()).hexdigest())
    digest = json.loads(out.decode().strip().splitlines()[-1])["ciphertext_sha256"]
    archive = spool / rehearse_module()["_ciphertext"](spool, digest)
    source = psql_text(env.pg.name, "SELECT (SELECT count(*) FROM beta.proposal)||'|'||(SELECT count(*) FROM "
                       "beta.occurrence)||'|'||(SELECT count(*) FROM beta.recovery_epoch_fence)||'|'||"
                       "(SELECT enabled::text FROM beta.authority)")
    rules, occurrences, fences, enabled = source.split("|")
    check(enabled == "true" and int(rules) > 0, f"the archived database is not an enabled, populated one: {source}")
    name = f"{PREFIX}restore-{t.lower()}"
    env.resources.append(name)      # tracked by run(): a leftover target is this run's cleanup failure
    target = subprocess.run(
        ["docker", "run", "-d", "--pull", "never", "--name", name, "--network", "none",
         "--tmpfs", "/var/lib/postgresql/data", "--label", "org.dincharya.restore=daily-isolated",
         "--label", f"{LABEL}=1", "-e", "POSTGRES_PASS" + "WORD=" + secrets.token_hex(16),
         "-e", "POSTGRES_DB=" + pgmod.DB, RESTORE_IMAGE],
        check=True, capture_output=True, text=True, timeout=120).stdout.strip()
    try:
        for _ in range(80):
            probe = subprocess.run(["docker", "exec", target, "psql", "-XqAt", "-U", "postgres", "-d", pgmod.DB,
                                    "-c", "SELECT 1"], capture_output=True, text=True, timeout=30)
            comm = subprocess.run(["docker", "exec", target, "cat", "/proc/1/comm"], capture_output=True, text=True)
            if probe.returncode == 0 and comm.stdout.strip() == "postgres":
                break
            time.sleep(0.5)
        else:
            raise Fail("restore target PostgreSQL did not become ready")
        run = subprocess.run(["bash", str(REPO / "scripts/daily-restore.sh"), target, str(archive), digest,
                              str(certificate), str(key)], capture_output=True, text=True, timeout=900, cwd=REPO,
                             env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
        check(run.returncode == 0, f"daily-restore.sh exited {run.returncode}: {run.stderr[-600:]}")
        restored = psql_text(target, "SELECT (SELECT count(*) FROM beta.proposal)||'|'||(SELECT count(*) FROM "
                             "beta.occurrence)||'|'||(SELECT count(*) FROM beta.recovery_epoch_fence)||'|'||"
                             "(SELECT enabled::text FROM beta.authority)||'|'||(SELECT count(*) FROM beta.occurrence "
                             "WHERE enabled AND starts>clock_timestamp())")
        r_rules, r_occurrences, r_fences, r_enabled, future = restored.split("|")
        stages = psql_text(target, "SELECT string_agg(stage||':'||violation_count, ',' ORDER BY id) FROM "
                           f"e0034_restore.validation_run WHERE archive_sha256='{digest}'")
        check((r_rules, r_occurrences) == (rules, occurrences), f"restored rows differ: {source} -> {restored}")
        check(r_enabled == "false" and future == "0" and int(r_fences) == int(fences) + 1,
              f"authority not fenced exactly once: {restored}")
        check(stages == "pre_fence:0,post_fence:0", f"validation evidence differs: {stages}")
        env.shared["daily_restore"] = dict(archive_sha256=digest, rules=int(rules), occurrences=int(occurrences),
                                           fences_after=int(r_fences), validation=stages)
    finally:
        removed = subprocess.run(["docker", "rm", "-f", "-v", target], capture_output=True, text=True, timeout=60)
        still = subprocess.run(["docker", "inspect", target], capture_output=True, timeout=60)
        if removed.returncode or still.returncode == 0:
            raise Fail(f"restore target {name} was not removed: {removed.stderr.strip()[-300:]}")


# id, function, FINAL-01 Level 3 rows, needs a clean-checkout export
CASES = [
    ("L3-LAPTOP-DEPLOY", laptop_deploy, ("OPS-01", "REM-08"), True),
    ("L3-REBOOT-RECOVERY", reboot_recovery, ("OPS-05",), False),
    ("L3-PERSISTENT-DB", persistent_database, ("OPS-05", "OPS-04"), False),
    ("L3-MISSED-REMINDERS", missed_reminders, ("REM-08", "OPS-01", "OPS-05"), False),
    ("L3-DUPLICATE-WORKER", duplicate_worker, ("OPS-02",), False),
    ("L3-BACKUP-RESTORE", backup_restore, ("OPS-04",), False),
    ("L3-DAILY-RESTORE", daily_restore, ("OPS-04",), False),
    ("L3-RELEASE-UPGRADE", release_upgrade, ("OPS-01", "OPS-04"), False),
    ("L3-UPGRADE-SESSION", upgrade_session, ("OPS-01", "OPS-04", "OPS-05"), False),
    ("L3-M11-UPGRADE", m11_upgrade, ("OPS-01", "OPS-04"), False),
    ("L3-R1-M11-UPGRADE", r1_m11_upgrade, ("OPS-01", "OPS-04"), False),
    ("L3-M12-UPGRADE", m12_upgrade, ("OPS-01", "OPS-04"), False),
    ("L3-POLL-UPGRADE", poll_upgrade, ("OPS-01", "OPS-04"), False),
    ("L3-M10-UPGRADE", m10_upgrade, ("OPS-01", "OPS-04"), False),
    ("L3-M9-UPGRADE", m9_upgrade, ("OPS-01", "OPS-04"), False),
    ("L3-M8-UPGRADE", m8_upgrade, ("OPS-01", "OPS-04"), False),
    ("L3-M7-UPGRADE", m7_upgrade, ("OPS-01", "OPS-04"), False),
    ("L3-CODE-SESSION", code_session, ("OPS-01", "OPS-04", "OPS-05"), False),
    ("L3-RENEWAL", renewal, ("OPS-01", "OPS-06"), False),
]
NEWEST = 13      # the release tool's last stage: the schema that a renewal or a code-only release finds
INSTALLED = {"L3-RELEASE-UPGRADE": 53, "L3-UPGRADE-SESSION": 53}   # through e0035_09, as the laptop's migration record lists


def run(selected, keep_on_failure=False, revision="HEAD", report=None, out=print):
    """Each case in a fresh environment. Exit 0 all passed; 1 any FAIL or CLEANUP-FAILED; 3 none failed but a case was
    NOT-RUN (Docker or the local postgres:17 image unavailable)."""
    results, created = [], set()
    reason = pgmod.docker_ready()
    for cid, fn, rows, export in selected:
        if reason:
            results.append(dict(id=cid, rows=list(rows), status="NOT-RUN", seconds=0.0, detail=reason))
            out(f"NOT-RUN {cid}: {reason}", flush=True)
            continue
        t0 = time.monotonic()
        env = L3Env(keep_on_failure=keep_on_failure)
        env.resources = []
        env.pg.installed, env.pg.m12 = INSTALLED.get(cid), cid in ("L3-RENEWAL", "L3-CODE-SESSION", "L3-DAILY-RESTORE")     # the current schema
        env.pg.m11 = env.pg.m12 or cid == "L3-M12-UPGRADE"
        env.pg.r1 = env.pg.m11 or cid == "L3-R1-M11-UPGRADE"
        env.pg.m10 = env.pg.r1 or cid in ("L3-POLL-UPGRADE", "L3-M11-UPGRADE")
        env.pg.m9 = env.pg.m10 or cid == "L3-M10-UPGRADE"
        env.pg.m8 = env.pg.m9 or cid == "L3-M9-UPGRADE"
        env.pg.m7 = env.pg.m8 or cid == "L3-M8-UPGRADE"
        env.pg.learning = env.pg.m4 = env.pg.m5 = env.pg.m6 = env.pg.m7 or cid == "L3-M7-UPGRADE"
        created |= {env.pg.name, env.pg.volume}
        status, detail = "PASS", ""
        try:
            if export:
                env.shared["revision"] = env.export(revision)
            env.up()
            env.boot()
            fn(env)
        except pgmod.DockerUnavailable as exc:
            status, detail = "NOT-RUN", str(exc)
        except Exception as exc:
            env.failed = True
            status, detail = "FAIL", f"{type(exc).__name__}: {exc}"
        except BaseException:
            env.failed = True
            raise
        finally:
            env.close()
            created |= set(env.resources)
        entry = dict(id=cid, rows=list(rows), status=status, seconds=round(time.monotonic() - t0, 1), detail=detail,
                     observed=json.loads(json.dumps(env.shared, default=str)))
        results.append(entry)
        out(f"{status:5} {cid} {entry['seconds']:6.1f}s {detail}", flush=True)
        if env.cleanup_error:
            results.append(dict(id="CLEANUP:" + cid, rows=[], status="CLEANUP-FAILED", seconds=0.0,
                                detail=env.cleanup_error))
            out(f"CLEANUP-FAILED {env.pg.name}: {env.cleanup_error}", flush=True)
    leftovers = None
    if not reason:
        leftovers = scoped_inventory()
        # This run's own containers and volumes, and any release restore scratch, must be gone. Other
        # dincharya-l3test resources (a concurrent run) are reported but are not this run's failure.
        own = sorted(set(leftovers["containers"] + leftovers["volumes"]) & created) + leftovers["restore_scratches"]
        if own:
            results.append(dict(id="CLEANUP:inventory", rows=[], status="CLEANUP-FAILED", seconds=0.0,
                                detail=f"resources of this run remain: {own}"))
        elif any(leftovers.values()):
            out(f"note: other {PREFIX}* resources present (not created by this run): {leftovers}", flush=True)
    passed = sum(r["status"] == "PASS" for r in results)
    failed = sum(r["status"] in ("FAIL", "CLEANUP-FAILED") for r in results)
    notrun = sum(r["status"] == "NOT-RUN" for r in results)
    out(f"{passed}/{len(results)} passed, {failed} failed, {notrun} not run; scoped inventory after: {leftovers}",
        flush=True)
    code = 1 if failed else 3 if notrun else 0
    if report:
        Path(report).write_text(json.dumps(dict(mode="rehearsal", exit=code, results=results,
                                                scoped_inventory_after=leftovers), indent=1) + "\n")
    return code
