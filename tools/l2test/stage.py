"""Stage a temp runtime root and custody for the real worker: all values synthetic and generated per run."""
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import time
from uuid import uuid4

ASSETS = Path(os.environ.get("DINCHARYA_ASTRO_ASSETS", "/home/vasu1765/dincharya-public-astro-assets"))
OWNER, BOT, BOT_USERNAME = 900000000101, 900000000102, "L2TestBot"
OTHER = 900000000103  # a second synthetic user, never authorized
REVISION, HOST = "1" * 40, "l2test-host"
LOGIN_ROLES = ("personal_gateway", "personal_worker", "personal_journal_attestor", "personal_operator")
CUTOVER_ROLES = ("personal_cutover_reviewer", "personal_cutover_executor")


def private_dir(path):
    Path(path).mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return Path(path)


def private_file(path, data):
    data = data.encode() if isinstance(data, str) else data
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def make_certs(directory):
    """Per-run test CA and a server certificate for localhost / 127.0.0.1 (openssl CLI)."""
    d = Path(directory)
    ext = d / "san.cnf"
    ext.write_text("subjectAltName=DNS:localhost,IP:127.0.0.1\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n")
    def run(*args):
        subprocess.run(["openssl", *args], check=True, capture_output=True)
    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(d / "ca.key"), "-out", str(d / "ca.pem"),
        "-subj", "/CN=l2test-ca", "-days", "2", "-addext", "basicConstraints=critical,CA:TRUE")
    run("req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(d / "server.key"), "-out", str(d / "server.csr"),
        "-subj", "/CN=localhost")
    run("x509", "-req", "-in", str(d / "server.csr"), "-CA", str(d / "ca.pem"), "-CAkey", str(d / "ca.key"),
        "-CAcreateserial", "-out", str(d / "server.pem"), "-days", "2", "-extfile", str(ext))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(d / "server.pem", d / "server.key")
    return ctx, d / "ca.pem"


class Stage:
    """Paths and secrets of one run."""

    def __init__(self, run_dir):
        self.run = private_dir(run_dir)
        self.root = private_dir(self.run / "root")
        self.custody = private_dir(self.run / "custody")
        self.journal, self.tip, self.receipts, self.archives, self.parked = (
            private_dir(self.run / n) for n in ("journal", "tip", "receipts", "archives", "parked"))
        self.relay_key = secrets.token_hex(32)
        self.token = f"{BOT}:{secrets.token_urlsafe(30)}"
        self.keys = {role: secrets.token_hex(32) for role in (*LOGIN_ROLES, *CUTOVER_ROLES)}
        self.start = self.end = self.launch_sha = None

    def write_files(self, start):
        """approval.json, role and relay keys, bot token, and the public astronomy assets."""
        from dincharya.attended_runtime import WHEEL
        self.start, self.end = start, start + 604800
        raw = json.dumps(dict(owner=OWNER, bot=BOT, bot_username=BOT_USERNAME, revision=REVISION, host=HOST,
                              profile="daily", start=self.start, end=self.end, commands=[]),
                         sort_keys=True, separators=(",", ":")).encode()
        private_file(self.root / "approval.json", raw)
        self.approval_raw = raw
        private_file(self.root / "relay.key", self.relay_key)
        private_file(self.root / "bot.key", self.token)
        private_file(self.root / "personal_gateway.key", self.keys["personal_gateway"])
        private_file(self.root / "personal_worker.key", self.keys["personal_worker"])
        for name in ("personal_journal_attestor", "personal_operator"):
            private_file(self.custody / (name + ".key"), self.keys[name])
        shutil.copyfile(ASSETS / "de440s.bsp", self.root / "de440s.bsp")
        shutil.copyfile(ASSETS / "wheels" / WHEEL, self.root / WHEEL)
        os.chmod(self.root / "de440s.bsp", 0o600)
        os.chmod(self.root / WHEEL, 0o600)


def provision(pg, stage, lead=12):
    """Roles, authority row, journal and an executed planned cutover so the real daily gate accepts the worker."""
    from psycopg import sql
    from dincharya.authority_journal import _atomic_write, canonical
    from dincharya.operational_custody import FileHeadCustody
    from dincharya.planned_cutover import PlannedCutover, plan_bytes
    from dincharya.segmented_journal import SegmentedJournal
    from contextlib import ExitStack

    with ExitStack() as stack:
        admin = stack.enter_context(pg.connect())
        for role, key in stage.keys.items():
            admin.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(key)))
        admin.execute("GRANT personal_journal_runtime TO personal_gateway,personal_worker,"
                      "personal_journal_attestor,personal_operator")
        admin.execute("INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback) "
                      "VALUES(true,%s,%s,true,interval '5 minutes')", (OWNER, BOT))
        admin.execute("INSERT INTO beta.live_release(epoch,digest,profile,opens,closes) SELECT epoch,%s,'daily',"
                      "now()-interval '1 day',now()-interval '1 hour' FROM beta.authority", (sha256(b"l2test prior").hexdigest(),))
        reviewer, executor = (stack.enter_context(pg.connect(role, stage.keys[role])) for role in CUTOVER_ROLES)
        baseline, = reviewer.execute("SELECT beta.cutover_baseline()").fetchone()
        key = os.urandom(32)
        private_file(stage.custody / "journal.key", key)
        private_file(stage.receipts / "receipt.key", os.urandom(32))
        _atomic_write(stage.parked, "STOP", b"")  # the cutover requires the parked (stopped) release state
        _atomic_write(stage.tip, "custody.lock", b"")
        journal = stack.enter_context(SegmentedJournal.create(stage.journal, key, authority_epoch=baseline["epoch"]))
        _atomic_write(stage.tip, "head.json", canonical(journal.head))
        journal.bind_tip_custodian(FileHeadCustody(stage.tip))
        archive = os.urandom(64)
        archive_sha = sha256(archive).hexdigest()
        private_file(stage.archives / (archive_sha + ".cms"), archive)
        proof = canonical(dict(archive_sha256=archive_sha, history_sha256=baseline["history_sha256"], restored=True))
        start = int(time.time()) + lead
        stage.write_files(start)
        raw = plan_bytes(baseline, stage.approval_raw, REVISION, HOST, archive_sha, proof, start)
        cutover = PlannedCutover(journal, stage.parked, stage.archives, raw, sha256(raw).hexdigest(), str(uuid4()), proof)
        cutover.prepare(reviewer)
        cutover.commit(executor)
        cutover.finish(reviewer)
        launch = canonical(dict(version=1, revision=REVISION, host=HOST, approval_sha256=sha256(stage.approval_raw).hexdigest(),
                                epoch=baseline["epoch"], expires_at=stage.end, journal_root=str(stage.journal),
                                tip_root=str(stage.tip), receipt_root=str(stage.receipts)))
        private_file(stage.custody / "launch.json", launch)
        stage.launch_sha = sha256(launch).hexdigest()
    return start


LUNAR_ROLES = ("personal_lunar_reviewer", "personal_lunar_publisher")


def publish_lunar(pg, stage, names=("incident/purnimanta-11",)):
    """Grant and publish reviewed lunar fixture profiles into the disposable database, exactly as the lunar-functional
    plan does (distinct attestor, reviewer and publisher sessions, journaled). The fixture bytes and review pins are read
    unchanged from the repository and re-verified by `lunar_fixture.load`. Run before the worker starts."""
    from contextlib import ExitStack
    from datetime import timedelta, timezone
    from psycopg import sql
    from dincharya.journal_runtime import JournalLunarAdministration
    from dincharya.operational_custody import FileHeadCustody
    from dincharya.segmented_journal import SegmentedJournal
    from tools.uat.isolated import lunar_fixture as fx

    repo = Path(__file__).resolve().parents[2]
    _, _, files = fx.load(repo)
    keys = {role: secrets.token_hex(32) for role in LUNAR_ROLES}
    published = {}
    with ExitStack() as stack:
        admin = stack.enter_context(pg.connect())
        for role, key in keys.items():
            admin.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(key)))
        tip = FileHeadCustody(stage.tip)
        journal = stack.enter_context(SegmentedJournal.open(
            stage.journal, (stage.custody / "journal.key").read_bytes(), trusted_head=tip.read()))
        journal.bind_tip_custodian(tip)
        attestor = stack.enter_context(pg.connect("personal_journal_attestor", stage.keys["personal_journal_attestor"]))
        reviewer = stack.enter_context(pg.connect("personal_lunar_reviewer", keys["personal_lunar_reviewer"]))
        publisher = stack.enter_context(pg.connect("personal_lunar_publisher", keys["personal_lunar_publisher"]))
        admin_api = JournalLunarAdministration(journal, attestor, reviewer, publisher)
        for name in names:
            artifact, qualification = files[f"{name}.profile"], files[f"{name}.qualification"]
            pin, qual = fx.digest(artifact), fx.digest(qualification)
            now, = admin.execute("SELECT clock_timestamp()").fetchone()
            expiry = (now.astimezone(timezone.utc) + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
            assert admin_api.authorize(qualification.decode("ascii"), qual, 1, expiry) == 1
            admin_api.publish(artifact.decode("ascii"), pin, qual, 1)
            published[name] = pin
    return published
