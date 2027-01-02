#!/usr/bin/env python3
"""One owner-attended session that takes the parked personal database to this release, under one approved digest.

  plan      read-only: render the canonical session plan from host pins and print its SHA-256 (nothing is started).
  run       execute exactly that plan, step by step; safe to rerun after an interruption.
  upgrade   plan and run in one step under one typed word, with the recovery passphrase from Windows.
  rollback  put the pre-migration volume back; possible only until the cutover starts.

It adds no release logic. `capture`, `verify_restore`, `rehearse`, `scrub` and `migrate` are the functions of
rehearse-release-migration.py, the cutover is daily-cutover.py in the pinned image, and every refusal of theirs stands.
STOP stays in place throughout, no application or relay starts and nothing is sent to Telegram. The session ends with
the release parked and the private Level 3 configuration written. 
Three procedures share these steps: the e0035 migration (completed on 26 December 2026), the code-only release and
renewal (CODE_STEPS: no migration, snapshot or rehearsal), and the one-step database upgrades from Milestone 6 onward.
`plan` and `upgrade` use the last one when the release changes the database, otherwise the code-only one, and take every
location from the installed release's completed session."""
import argparse
import fcntl
import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import time
from uuid import uuid4

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(REPO), str(REPO / "scripts")) if p not in sys.path]
from dincharya.authority_journal import _atomic_write, canonical  # noqa: E402
from dincharya.operational_custody import private_bytes, private_root  # noqa: E402

SCOPE = "personal e0035 upgrade session"
MAX_WINDOW = 72 * 3600      # the database is parked under STOP for the whole window
LEAD = 600                  # seconds from the cutover step to the opening of the approval
LENGTH = 35 * 86400         # planned_cutover.py and e0038_02 accept daily approvals of 7 or 35 days
APP = "sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca"
STATE = Path.home() / ".local/state/dincharya-personal"
CHAIN = STATE / "m2-stage1/replacement-0031"
STEPS = (
    ("PREFLIGHT", "Read only: exact clean revision, release manifest, source closeout, daemon, images, STOP, container, volumes."),
    ("START-DB", "docker start of the parked database only. It must be e0035, idle, at the journal's epoch."),
    ("SCRUB", "Full integrity scrub of the authority journal. Refreshes its 24-hour scrub stamp; the head and tip stay equal."),
    ("BACKUP", "Encrypted archive with the unchanged daily-backup.sh and its capture; the database must not change meanwhile."),
    ("BACKUP-RESTORE", "Restore that archive into a networkless disposable PostgreSQL; rows, sequences and history must be equal."),
    ("REHEARSE", "Restore it again and apply e0036_00, e0036_01 and e0037_00 there; every existing row must be unchanged."),
    ("SNAPSHOT", "Stop the database cleanly, copy its volume to the snapshot volume, require equal digests, start it again."),
    ("MIGRATE", "Apply the same three files to the personal database, then verify rows, defaults, constraints and schema."),
    ("NEW-BACKUP", "Encrypted archive and capture of the upgraded database."),
    ("NEW-RESTORE", "Restore it into a networkless disposable PostgreSQL; inventory and history must be equal."),
    ("CUTOVER", "Journaled release renewal: a 35-day daily approval opening ten minutes later, bound to the new archive."),
    ("PARK", "Write the release export, launch custody, compose environment, operator approval and Level 3 configuration. STOP stays."),
)
ORDER = [name for name, _ in STEPS]
ROLLBACK = ("Only before CUTOVER starts: stop the database, keep the current volume as <snapshot>_failed, copy the snapshot "
            "back, require its digest and an inventory equal to the backup capture, then stop the database.")
CODE_SCOPE = "personal code-only release session"
CODE_TEXT = {
    "START-DB": "docker start of the parked database only. It must already have this release's schema and be idle, "
                "at the journal's epoch.",
    "NEW-BACKUP": "Encrypted archive and capture of the unchanged database. A cutover accepts only an archive no earlier cutover used."}
CODE_STEPS = tuple((name, CODE_TEXT.get(name, text)) for name, text in STEPS
                   if name in ("PREFLIGHT", "START-DB", "SCRUB", "NEW-BACKUP", "NEW-RESTORE", "CUTOVER", "PARK"))
CODE_ROLLBACK = ("Nothing is migrated. Stopping before CUTOVER leaves the installed release as it is. After it, recovery is "
                 "forward only: keep STOP and inspect.")
M7_SCOPE = "personal e0041 upgrade session"
M7_TEXT = {
    "START-DB": "docker start of the parked database only. It must be the Milestone 6 schema and idle.",
    "REHEARSE": "Restore it again and apply e0042_00 there; every existing row must be unchanged.",
    "MIGRATE": "Apply the same file to the personal database, then verify rows, defaults, constraints and schema."}
M7_STEPS = tuple((name, M7_TEXT.get(name, text)) for name, text in STEPS)
M8_SCOPE = "personal e0042 upgrade session"
M8_TEXT = {**M7_TEXT,
           "START-DB": "docker start of the parked database only. It must be the Milestone 7 schema and idle.",
           "REHEARSE": "Restore it again and apply e0043_00 there; every existing row must be unchanged."}
M8_STEPS = tuple((name, M8_TEXT.get(name, text)) for name, text in STEPS)
M9_SCOPE = "personal e0043 upgrade session"
M9_TEXT = {**M7_TEXT,
           "START-DB": "docker start of the parked database only. It must be the Milestone 8 schema and idle.",
           "REHEARSE": "Restore it again and apply e0044_00 there; every existing row must be unchanged."}
M9_STEPS = tuple((name, M9_TEXT.get(name, text)) for name, text in STEPS)
M10_SCOPE = "personal e0044 upgrade session"
M10_TEXT = {**M7_TEXT,
            "START-DB": "docker start of the parked database only. It must be the Milestone 9 schema and idle.",
            "REHEARSE": "Restore it again and apply e0045_00, e0045_01, e0046_00 and e0047_00 there; every existing row must be unchanged."}
M10_STEPS = tuple((name, M10_TEXT.get(name, text)) for name, text in STEPS)
R1_SCOPE = "personal e0047 upgrade session"
R1_TEXT = {**M7_TEXT,
           "START-DB": "docker start of the parked database only. It must be the Milestone 10 schema and idle.",
           "REHEARSE": "Restore it again and apply e0048_00 there; every existing row must be unchanged."}
R1_STEPS = tuple((name, R1_TEXT.get(name, text)) for name, text in STEPS)
M11_SCOPE = "personal e0048 upgrade session"                     # from R1
M10_M11_SCOPE = "personal e0047 to e0049 upgrade session"        # from Milestone 10, with R1 in the same step
M11_TEXT = {**M7_TEXT,
            "START-DB": "docker start of the parked database only. It must be the R1 schema and idle.",
            "REHEARSE": "Restore it again and apply e0049_00 there; every existing row must be unchanged."}
M11_STEPS = tuple((name, M11_TEXT.get(name, text)) for name, text in STEPS)
M10_M11_TEXT = {**R1_TEXT,
                "REHEARSE": "Restore it again and apply e0048_00 and e0049_00 there; every existing row must be unchanged.",
                "MIGRATE": "Apply the same files to the personal database, then verify rows, defaults, constraints and schema."}
M10_M11_STEPS = tuple((name, M10_M11_TEXT.get(name, text)) for name, text in STEPS)
M12_SCOPE = "personal e0049 upgrade session"
M12_TEXT = {**M7_TEXT,
            "START-DB": "docker start of the parked database only. It must be the Milestone 11 schema and idle.",
            "REHEARSE": "Restore it again and apply every file of database/experimental/m12 there; every existing row must be unchanged."}
M12_STEPS = tuple((name, M12_TEXT.get(name, text)) for name, text in STEPS)
PROCEDURES = {SCOPE: (STEPS, ROLLBACK), CODE_SCOPE: (CODE_STEPS, CODE_ROLLBACK), M7_SCOPE: (M7_STEPS, ROLLBACK), M8_SCOPE: (M8_STEPS, ROLLBACK), M9_SCOPE: (M9_STEPS, ROLLBACK),
              M10_SCOPE: (M10_STEPS, ROLLBACK), R1_SCOPE: (R1_STEPS, ROLLBACK), M11_SCOPE: (M11_STEPS, ROLLBACK),
              M10_M11_SCOPE: (M10_M11_STEPS, ROLLBACK), M12_SCOPE: (M12_STEPS, ROLLBACK)}
STAGE = {SCOPE: 1, CODE_SCOPE: 1, M7_SCOPE: 6, M8_SCOPE: 7, M9_SCOPE: 8, M10_SCOPE: 9, R1_SCOPE: 10, M11_SCOPE: 11, M10_M11_SCOPE: 12, M12_SCOPE: 13}        # the entry of the release tool's STAGES a procedure applies


class Stop(Exception):
    """A refusal or failed check. STOP is untouched and nothing is retried automatically."""


def require(condition, reason):
    if not condition:
        raise Stop(reason)


def run(*argv, data=None, timeout=180, cwd=None):
    done = subprocess.run(argv, input=data, stdin=None if data is not None else subprocess.DEVNULL,
                          capture_output=True, timeout=timeout, cwd=cwd)
    if done.returncode:
        # Only the program and its last diagnostic line; no arguments, environment or rows.
        last = (done.stderr.decode(errors="replace").strip().splitlines() or [""])[-1][:200]
        raise Stop(f"{argv[0]} {argv[1] if len(argv) > 1 else ''} exited {done.returncode}: {last}")
    return done.stdout.decode().strip()


def private_file(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def volume_exists(name):
    return name in run("docker", "volume", "ls", "-q", "--filter", f"name=^{name}$").splitlines()


def release():
    return runpy.run_path(str(REPO / "scripts/rehearse-release-migration.py"), run_name="upgrade_session_release")


# -- plan ----------------------------------------------------------------------------------------------------------
def installed_session():
    """(work directory, its private configuration, progress) of the session that wrote the approval now in force: the
    installed release's own, or its latest renewal."""
    approval = sha256((STATE / "operator/approval.json").read_bytes()).hexdigest()
    for work in sorted(STATE.glob("m2-release-*")):
        if (work / "l3-config.json").exists():
            pins, state = (json.loads(private_bytes(private_root(work), name, 65536)) for name in ("l3-config.json", "progress.json"))
            if state["results"].get("CUTOVER", {}).get("approval_sha256") == approval:
                require("PARK" in state["done"] and work.name.startswith("m2-release-" + pins["revision"][:12]), "the installed session is not complete")
                launch = private_bytes(private_root(Path(pins["env_file"]).parent / "launch-custody"), "launch.json", 8192)
                require(sha256(launch).hexdigest() == state["results"]["PARK"]["custody_sha256"] == pins["custody_sha256"],
                        "the installed launch differs from the completed session")
                return work, pins, state
    raise Stop("no completed session of the installed release matches the approval")


def migration_record():
    """The newest migration applied to the personal database by any completed session."""
    records = [Path(state["results"]["MIGRATE"]["record"]) for state in
               (json.loads(path.read_bytes()) for path in STATE.glob("m2-release-*/progress.json"))
               if "MIGRATE" in state["done"] and not state.get("rolled_back")]
    require(records, "no migration record of the personal database")
    newest = max(records, key=lambda path: path.stat().st_mtime)
    require(json.loads(newest.read_bytes())["database"] == "personal", "the migration record is not the personal one")
    return str(newest)


def personal_target(attempt=1):
    """The installed release's own locations and pins, from its completed session (metadata and digests only). Every attempt
    has its own output directories and snapshot."""
    _, pins, _ = installed_session()
    name = run("git", "-C", str(REPO), "rev-parse", "HEAD")[:12] + (f"-attempt-{attempt}" if attempt > 1 else "")
    return dict(
        container=pins["db_container"], volume="dincharya_personal_pg17", network="dincharya-personal_private",
        snapshot=f"dincharya_personal_pg17_pre_{name}",
        operator_root=pins["operator_root"], journal=str(CHAIN / "journal-parent/authority"), tip=str(CHAIN / "tip"),
        receipts=str(STATE / "m2-stage1/receipts"), custody_source=str(Path(pins["env_file"]).parent / "launch-custody"),
        reviewer_passfile=str(STATE / "m2-stage1/reviewer/personal_cutover_reviewer.pgpass"),
        executor_passfile=str(STATE / "m2-stage1/executor/personal_cutover_executor.pgpass"),
        bootstrap=str(STATE / "admin/pg-bootstrap"), migration=migration_record(),
        **{name: pins[name] for name in ("recipient_pem", "recipient_sha256", "recovery_key", "recovery_key_sha256")},
        work=str(STATE / f"m2-release-{name}"), renewal=str(CHAIN / f"renewal-{name}"))


def database_changed(operator_root):
    """True when this release has other database files than the release approved now."""
    approved_now = json.loads((Path(operator_root) / "approval.json").read_bytes())["revision"]
    return bool(run("git", "-C", str(REPO), "diff", "--name-only", approved_now, "HEAD", "--", "database"))


def upgrade_scope(target):
    """The step to this release's schema from what the last migration record installed: Milestone 11 on either way, R1, or Milestone 10. START-DB
    compares the database itself with the same step and refuses any other schema."""
    stages, installed = release()["STAGES"], json.loads(Path(target["migration"]).read_bytes())["scope"]
    if installed in (stages[STAGE[M11_SCOPE]].migration, stages[STAGE[M10_M11_SCOPE]].migration):
        return M12_SCOPE
    return M11_SCOPE if installed == stages[STAGE[R1_SCOPE]].migration else M10_M11_SCOPE


def changed_files(operator_root, database=False):
    """Every file that differs from the release approved now, except documentation and tests. No database file may. A renewal
    changes none."""
    approved_now = json.loads((Path(operator_root) / "approval.json").read_bytes())["revision"]
    names = run("git", "-C", str(REPO), "diff", "--name-only", approved_now, "HEAD", "--", ".", ":!docs", ":!tests", ":!*.md").splitlines()
    require(database or not any(name.startswith("database/") for name in names), "this release changes the database; it is not code-only")
    return names


def file_names(files):
    """A code-only plan lists plain names, a plan with a database step [name, digest]."""
    return [name if isinstance(name, str) else name[0] for name in files]


def render(target, hours, now=None, scope=SCOPE, migrated=False):
    """`migrated`: an earlier attempt already applied this revision's database files, so only the code is left."""
    opens = int(now or time.time())
    head = json.loads(private_bytes(private_root(target["tip"]), "head.json", 8192))
    steps, rollback = PROCEDURES[scope]
    return canonical(dict(
        version=1, scope=scope, revision=run("git", "-C", str(REPO), "rev-parse", "HEAD"),
        host=run("docker", "info", "--format", "{{.ID}}"), opens=opens, expires=opens + int(hours * 3600), target=target,
        epoch=head["authority_epoch"], migration_sha256=sha256(Path(target["migration"]).read_bytes()).hexdigest(),
        files=changed_files(target["operator_root"], migrated) if scope == CODE_SCOPE else [[name, pin] for name, pin, _ in release()["STAGES"][STAGE[scope]].chain(REPO)],
        steps=[list(step) for step in steps], rollback=rollback))


def approved(path, pin, late=False):
    """`late`: a rollback, or the last step after the cutover, may finish after the window."""
    path = Path(path).resolve()
    raw = private_bytes(private_root(path.parent), path.name, 65536)
    plan = json.loads(raw)
    require(pin and sha256(raw).hexdigest() == pin and canonical(plan) == raw, "approval does not match this exact plan file")
    steps, rollback = PROCEDURES.get(plan["scope"], ((), None))
    require(rollback and plan["version"] == 1 and plan["steps"] == [list(s) for s in steps]
            and plan["rollback"] == rollback, "plan steps differ from this revision's procedure")
    require(0 < plan["expires"] - plan["opens"] <= MAX_WINDOW and plan["opens"] <= time.time()
            and (late or time.time() < plan["expires"]),
            "outside the approved window")
    return plan


# -- session -------------------------------------------------------------------------------------------------------
class Again(Exception):
    """An interrupted cutover was undone; make a new attempt."""


def again():
    raise Again


class Session:
    """`ask`, `unlock`, `source_checks` and entries of `R` are the only seams the disposable rehearsal replaces."""

    def __init__(self, plan, digest, ask=input, unlock=None, out=print):
        self.plan, self.digest, self.t, self.ask, self.out = plan, digest, plan["target"], ask, out
        self.unlock = unlock or (lambda: getpass.getpass("CMS recovery key passphrase: ").encode())
        self.passphrase, self.R = None, release()
        self.container, self.stage = self.t["container"], self.R["STAGES"][STAGE[plan["scope"]]]
        self.code_only, self.order = plan["scope"] == CODE_SCOPE, [name for name, _ in plan["steps"]]
        self.work = Path(self.t["work"])
        self.work.mkdir(mode=0o700, exist_ok=True)
        private_root(self.work)
        self.lock = open(self.work / "session.lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop("another upgrade session is running") from None
        path = self.work / "progress.json"
        self.state = json.loads(path.read_bytes()) if path.exists() else dict(plan=digest, done=[], started=None, results={})
        require(self.state["plan"] == digest, "the session directory belongs to a different plan")

    def save(self):
        _atomic_write(self.work, "progress.json", canonical(self.state))

    def result(self, step):
        return self.state["results"][step]

    def fresh(self, name):
        """A new private output directory for each attempt; earlier evidence is kept."""
        for n in range(1, 100):
            path = self.work / f"{name}-{n}"
            if not path.exists():
                path.mkdir(mode=0o700)
                return path
        raise Stop(f"too many attempts of {name}")

    def pass_once(self):
        if self.passphrase is None:
            self.passphrase = self.unlock()
            require(self.passphrase, "the recovery passphrase is required")
        return self.passphrase

    def derived(self, name, **fields):
        """A release-tool plan inside this approval: same revision, host, STOP and target, at most two hours."""
        opens = max(self.plan["opens"], int(time.time()) - 300)     # WSL time sync can step the wall clock back
        plan = dict(revision=self.plan["revision"], host=self.plan["host"], opens=opens, operator_root=self.t["operator_root"],
                    expires=min(opens + 7200, self.plan["expires"]), **fields)
        _atomic_write(self.work, f"{name}-plan.json", canonical(plan))
        return plan

    def restore_plan(self, name, scope, backup, output):
        return self.derived(name, scope=scope, output=str(output), **backup,
                            **{k: self.t[k] for k in ("recipient_pem", "recipient_sha256", "recovery_key", "recovery_key_sha256")})

    def window(self):
        self.R["remaining"](dict(operator_root=self.t["operator_root"], opens=self.plan["opens"], expires=self.plan["expires"]))

    def confirm(self, text, word):
        require(self.ask(f"{text}\nType {word} to continue: ").strip() == word, "the owner did not confirm")

    def live(self, sql, role="personal_backup"):
        return self.R["reader"](self.container, role)(sql)

    # database container ---------------------------------------------------------------------------------------
    def running(self):
        return run("docker", "inspect", "-f", "{{.State.Running}}", self.container) == "true"

    def start_db(self):
        if not self.running():
            run("docker", "start", self.container)
        for _ in range(90):
            try:
                if self.live("SELECT 1;", "postgres") == "1":
                    return
            except subprocess.SubprocessError:
                pass
            time.sleep(1)
        raise Stop("the database did not become ready")

    def stop_db(self):
        if self.running():
            require(self.live(self.R["SESSIONS"], "postgres") == "0", "a client session is connected")
            run("docker", "stop", "-t", "60", self.container)
        require(not self.running(), "the database is still running")

    def helper(self, script, *mounts):
        """A networkless one-shot container of the pinned PostgreSQL image over named volumes."""
        for name in (m.split(":")[0] for m in mounts):
            require(volume_exists(name), f"volume {name} is missing")
        return run("docker", "run", "--rm", "--pull", "never", "--network", "none", "--user", "0:0",
                   *(a for m in mounts for a in ("-v", m)), "--entrypoint", "bash", self.R["PG"], "-euo", "pipefail", "-c", script,
                   timeout=900)

    def volume_digest(self, name):
        return self.helper('cd /v; { find . -printf "%p %y %U:%G %m %l\\n" | LC_ALL=C sort; '
                           'find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum; } | sha256sum',
                           f"{name}:/v:ro").split()[0]

    def copy_volume(self, source, target, step):
        require(not volume_exists(target), f"volume {target} already exists; inspect it first")
        run("docker", "volume", "create", "--label", f"org.dincharya.upgrade-session={self.digest}",
            "--label", f"org.dincharya.upgrade-step={step}", target)
        self.helper("cp -a /from/. /to/; sync", f"{source}:/from:ro", f"{target}:/to")
        digest = self.volume_digest(source)
        require(self.volume_digest(target) == digest, f"the copy of {source} differs")
        return digest

    # steps ----------------------------------------------------------------------------------------------------
    def source_checks(self):
        require(not run("docker", "ps", "-q", "--filter", "label=com.docker.compose.project=dincharya-api"),
                "the service for the app is running and uses the database. Stop it first: python -B scripts/personal-api.py stop")
        run("bash", "scripts/m2-personal-preflight.sh", self.plan["revision"], self.t["operator_root"], sys.executable,
            cwd=REPO, timeout=300)

    def preflight(self):
        self.source_checks()
        require(run("docker", "info", "--format", "{{.ID}}") == self.plan["host"], "a different Docker daemon")
        require(run("findmnt", "-n", "-M", "/dev/shm", "-o", "FSTYPE") == "tmpfs", "/dev/shm must be tmpfs")
        self.R["parked_container"](self.container)
        mounts = json.loads(run("docker", "inspect", "-f", "{{json .Mounts}}", self.container))
        require([m["Name"] for m in mounts if m["Destination"] == "/var/lib/postgresql/data"] == [self.t["volume"]],
                "the database container uses another volume")
        require(sha256(Path(self.t["migration"]).read_bytes()).hexdigest() == self.plan["migration_sha256"],
                "the installed migration record changed")
        require(self.code_only or "SNAPSHOT" in self.state["done"] or not volume_exists(self.t["snapshot"])
                or self.own_snapshot(), "the snapshot volume already exists")
        require(not Path(self.t["renewal"]).exists(), "the renewal directory already exists")
        for name in ("reviewer_passfile", "executor_passfile"):
            require(Path(self.t[name]).stat().st_size > 0, f"{name} is empty")
        return {}

    def own_snapshot(self):
        return self.own_volume(self.t["snapshot"], "SNAPSHOT")

    def own_volume(self, name, step):
        label = '{{index .Labels "org.dincharya.upgrade-session"}} {{index .Labels "org.dincharya.upgrade-step"}}'
        return run("docker", "volume", "inspect", "-f", label, name) == f"{self.digest} {step}"

    def start_step(self):
        self.start_db()
        with open(REPO / "scripts/daily-health.sh", "rb") as script:
            health = json.loads(run("docker", "exec", "-i", self.container, "bash", "-s", data=script.read()))
        require(not health["poller"] and not health["worker"], "the personal runtime is running")
        # A held delivery is settled and stays held. One that a crash left open is closed by the runtime, which has the journal.
        require(self.live("SELECT NOT EXISTS(SELECT FROM beta.slot WHERE state='sending') AND NOT EXISTS(SELECT FROM beta.ui_call "
                          "WHERE state='reserved');") == "t",
                "the bot was cut off while sending; run personal-operate.py enable, wait two minutes, run disable, then try again")
        schema = self.R["SCHEMA_CURRENT"] if self.code_only else self.stage.schema
        require(self.live(schema) == "t", "the installed database does not have the expected schema")
        authority = json.loads(self.live(self.R["AUTHORITY"]))
        require(authority == {"epoch": self.plan["epoch"], "enabled": True}, "the live authority differs from the plan")
        return {k: health[k] for k in ("enabled", "pending", "uncertain", "ui_unsettled")}

    def scrub(self):
        result = self.R["scrub"](self.container, Path(self.t["operator_root"]), Path(self.t["journal"]), Path(self.t["tip"]),
                                 Path(self.t["custody_source"]))
        self.state["head"] = self.journal_head()        # rollback is possible only while the journal is still here
        return result

    def backup(self, name, migration):
        spool = self.fresh(name)
        digest, record, rows, _ = self.R["capture"](
            self.container, spool, Path(self.t["recipient_pem"]), self.t["recipient_sha256"], Path(self.t["operator_root"]),
            REPO, schema="release", migration=Path(migration))
        return dict(archive_root=str(spool), archive_sha256=digest, capture_sha256=record), rows

    def first_backup(self):
        archive, rows = self.backup("backup", self.t["migration"])
        return dict(archive=archive, rows=rows)

    def verify(self, name, archive):
        output = self.fresh(name)
        done = self.R["verify_restore"](self.restore_plan(name, self.R["VERIFY_SCOPE"], archive, output), output, self.pass_once())
        return dict(output=str(output), rows=done["rows"], tables=done["tables"], history=done["restored_history_sha256"])

    def backup_restore(self):
        return self.verify("backup-restore", self.result("BACKUP")["archive"])

    def rehearse(self):
        output = self.fresh("rehearsal")
        plan = self.restore_plan("rehearsal", self.stage.rehearsal, self.result("BACKUP")["archive"], output)
        done = self.R["rehearse"](plan, self.stage.chain(REPO), output, self.pass_once())
        record = output / "rehearsal.json"
        return dict(record=str(record), sha256=sha256(record.read_bytes()).hexdigest(), rows=done["rows"], tables=done["tables"])

    def snapshot(self):
        if volume_exists(self.t["snapshot"]):       # an interrupted copy made by this same plan
            require(self.own_snapshot(), "the snapshot volume belongs to something else")
            run("docker", "volume", "rm", self.t["snapshot"])
        self.stop_db()
        digest = self.copy_volume(self.t["volume"], self.t["snapshot"], "SNAPSHOT")
        self.start_db()
        return dict(volume=self.t["snapshot"], digest=digest)

    def migrate(self):
        rehearsal, output = self.result("REHEARSE"), self.fresh("migration")
        plan = self.derived("migration", scope=self.stage.migration, container=self.container, output=str(output),
                            rehearsal=rehearsal["record"], rehearsal_sha256=rehearsal["sha256"], **self.result("BACKUP")["archive"])
        self.confirm(f"The rehearsal kept all {rehearsal['rows']} rows in {rehearsal['tables']} tables. Next: apply "
                     f"{len(self.plan['files'])} migrations to the personal database.", "migrate")
        self.begin("MIGRATE")
        done = self.R["migrate"](plan, self.stage.chain(REPO), output)
        return dict(record=str(output / "migration.json"), applied=[n for n, _ in done["applied"]], rows=done["rows"])

    def new_backup(self):
        archive, rows = self.backup("new-backup", self.t["migration"] if self.code_only else self.result("MIGRATE")["record"])
        return dict(archive=archive, rows=rows)

    def new_restore(self):
        return self.verify("new-restore", self.result("NEW-BACKUP")["archive"])

    def cutover_tool(self, action, *extra):
        mounts = [(REPO, "/repo", True), (self.t["operator_root"], "/state", True),
                  (Path(self.t["renewal"]) / "review", "/custody", True), (self.t["journal"], "/journal/authority", False),
                  (self.t["tip"], "/tip", False), (self.result("NEW-BACKUP")["archive"]["archive_root"], "/archive", True)]
        return run("docker", "run", "--rm", "--pull", "never", "--network", self.t["network"], "--read-only",
                   "--user", f"{os.getuid()}:{os.getgid()}", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                   *(a for src, dst, ro in mounts for a in ("--mount", f"type=bind,src={src},dst={dst}" + (",readonly" if ro else ""))),
                   "--workdir", "/repo", "-e", "PYTHONPATH=/repo", "--entrypoint", "python", APP, "-B", "scripts/daily-cutover.py",
                   action, *extra, "--state", "/state", "--custody", "/custody", "--journal", "/journal/authority", "--tip", "/tip",
                   "--archive", "/archive", "--socket", "db", "--revision", self.plan["revision"], "--host", self.plan["host"]).encode()

    def journal_head(self):
        return sha256(private_bytes(private_root(self.t["tip"]), "head.json", 8192)).hexdigest()

    def cutover(self):
        """Prepare, commit and finish one journaled cutover. A rerun reconciles the recorded operation first."""
        if self.state["started"] == "CUTOVER" and self.journal_head() != self.state["cutover"]["head"]:
            args = self.state["cutover"]["args"]
            try:
                return self.finish_cutover(args)            # accepts only an exact committed operation
            except Stop:
                if time.time() < self.state["cutover"]["expires"] - 15:
                    self.cutover_tool("prepare", *args)     # refuses a committed or cancelled operation or a changed baseline
                    self.cutover_tool("commit", *args)
                    return self.finish_cutover(args)
                self.cutover_tool("cancel", *args)          # expired: refuses if the database committed it
        # Nothing was journaled, or the expired operation is now cancelled in the database and the journal.
        self.state["started"] = None
        self.save()
        args = self.new_cutover()
        self.cutover_tool("prepare", *args)
        self.cutover_tool("commit", *args)
        return self.finish_cutover(args)

    def new_cutover(self):
        renewal, archive = Path(self.t["renewal"]), self.result("NEW-BACKUP")["archive"]
        if self.state.get("renewal"):                       # this session's own earlier attempt
            if renewal.exists():
                self.drop_credentials()
                os.replace(renewal, self.fresh("superseded-cutover") / "renewal")
        self.state["renewal"] = True
        self.save()
        renewal.mkdir(mode=0o700)
        review = renewal / "review"
        review.mkdir(mode=0o700)
        prior = json.loads(private_bytes(private_root(self.t["operator_root"]), "approval.json", 65536))
        start = int(time.time()) + LEAD
        approval = canonical(dict(prior, revision=self.plan["revision"], host=self.plan["host"], profile="daily", commands=[],
                                  start=start, end=start + LENGTH))
        private_file(review / "next-approval.json", approval)
        private_file(review / "restore-review.json", (Path(self.result("NEW-RESTORE")["output"]) / "restore-review.json").read_bytes())
        private_file(review / "journal.key", private_bytes(private_root(self.t["custody_source"]), "journal.key", 32))
        for role in ("reviewer", "executor"):
            private_file(review / f"personal_cutover_{role}.pgpass", Path(self.t[f"{role}_passfile"]).read_bytes())
        raw = self.cutover_tool("plan", "--archive-sha", archive["archive_sha256"], "--expires", str(start))
        private_file(review / "cutover-plan.json", raw)
        args = ["--plan-sha", sha256(raw).hexdigest(), "--operation", str(uuid4())]
        self.confirm(f"Release {self.plan['revision']}\nDaily approval {time.strftime('%F %T', time.gmtime(start))} to "
                     f"{time.strftime('%F %T', time.gmtime(start + LENGTH))} UTC\nVerified archive {archive['archive_sha256']}\n"
                     f"Cutover plan {args[1]}\nSTOP stays in place.", "cutover")
        self.state["cutover"] = dict(args=args, expires=start, head=self.journal_head())
        self.begin("CUTOVER")
        return args

    def finish_cutover(self, args):
        self.cutover_tool("finish", *args)
        approval = (Path(self.t["renewal"]) / "review/next-approval.json").read_bytes()
        return dict(plan_sha256=args[1], operation=args[3], approval_sha256=sha256(approval).hexdigest(),
                    opens=json.loads(approval)["start"])

    def drop_credentials(self):
        for name in ("journal.key", "personal_cutover_reviewer.pgpass", "personal_cutover_executor.pgpass"):
            (Path(self.t["renewal"]) / "review" / name).unlink(missing_ok=True)     # this session's own copies

    def launch(self, approval, journal="/run/daily-journal", tip="/run/daily-tip", receipts="/run/daily-receipts"):
        return canonical(dict(version=1, revision=self.plan["revision"], host=self.plan["host"], epoch=self.plan["epoch"],
                              approval_sha256=sha256(approval).hexdigest(), expires_at=json.loads(approval)["end"],
                              journal_root=journal, tip_root=tip, receipt_root=receipts))

    def park(self):
        renewal, operator = Path(self.t["renewal"]), private_root(self.t["operator_root"])
        approval = (renewal / "review/next-approval.json").read_bytes()
        source, custody = renewal / "source", renewal / "launch-custody"
        for path in (source, custody):                  # only this step writes them
            shutil.rmtree(path, ignore_errors=True)
            path.mkdir(mode=0o700)
        tar = subprocess.run(["git", "-C", str(REPO), "archive", self.plan["revision"]], check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(source)], input=tar, check=True, capture_output=True)
        for name in ("journal.key", "personal_journal_attestor.key", "personal_operator.key"):
            private_file(custody / name, private_bytes(private_root(self.t["custody_source"]), name, 1024))
        launch = self.launch(approval)
        private_file(custody / "launch.json", launch)
        env = dict(REVIEWED_SOURCE=source, OPERATOR_ROOT=operator, PG_BOOTSTRAP_FILE=self.t["bootstrap"], DAILY_CUSTODY_ROOT=custody,
                   DAILY_JOURNAL_ROOT=self.t["journal"], DAILY_TIP_ROOT=self.t["tip"], DAILY_RECEIPT_ROOT=self.t["receipts"],
                   DINCHARYA_MODEL_MODE="mock")
        _atomic_write(renewal, "compose.env", "".join(f"{k}={v}\n" for k, v in env.items()).encode())
        prior = private_bytes(operator, "approval.json", 65536)
        if prior != approval:
            _atomic_write(renewal, "prior-operator-approval.json", prior)
            _atomic_write(operator, "approval.json", approval)
        _atomic_write(self.work, "l3-config.json", canonical(dict(
            revision=self.plan["revision"], env_file=str(renewal / "compose.env"), custody_sha256=sha256(launch).hexdigest(),
            operator_root=str(operator), db_container=self.container, evidence=str(self.work / "l3-evidence"), probe_title="L3 probe",
            **{k: self.t[k] for k in ("recipient_pem", "recipient_sha256", "recovery_key", "recovery_key_sha256")})))
        self.drop_credentials()                          # only now is the finished cutover on record
        return dict(custody_sha256=sha256(launch).hexdigest(), l3_config=str(self.work / "l3-config.json"))

    # driver ---------------------------------------------------------------------------------------------------
    TABLE = dict(zip(ORDER, ("preflight", "start_step", "scrub", "first_backup", "backup_restore", "rehearse", "snapshot",
                             "migrate", "new_backup", "new_restore", "cutover", "park")))

    def begin(self, step):
        """From here the step has effects that must not be repeated blindly."""
        self.state["started"] = step
        self.save()

    def execute(self):
        require(not self.state.get("rolled_back"), "this session was rolled back; a new plan is required")
        require(not self.state.get("rolling_back"), "a rollback was interrupted; run rollback again")
        require(self.state["started"] != "MIGRATE", "the migration was interrupted or failed; inspect, then run rollback")
        for step in self.order:
            if step in self.state["done"]:
                continue
            self.window()
            if self.state["done"] and step not in ("START-DB", "SNAPSHOT"):
                self.start_db()                          # a resumed session after a host restart
            self.out(f"-- {step}", flush=True)
            result = getattr(self, self.TABLE[step])()
            self.state["results"][step] = result
            self.state["done"].append(step)
            self.state["started"] = None
            self.save()
            self.out(f"PASS  {step}", flush=True)

    def rollback(self):
        require("SNAPSHOT" in self.state["done"], "nothing to roll back: the personal database was not changed")
        require("CUTOVER" not in self.state["done"] and self.journal_head() == self.state["head"],
                "the bot was used or the cutover started after the snapshot; going back would lose that. Run upgrade to finish instead")
        require(not self.state.get("rolled_back"), "already rolled back")
        require((Path(self.t["operator_root"]) / "STOP").exists(), "STOP is not in place; stop the bot first")
        self.R["parked_container"](self.container)
        snapshot, failed = self.result("SNAPSHOT"), self.t["snapshot"] + "_failed"
        require(self.volume_digest(snapshot["volume"]) == snapshot["digest"], "the snapshot changed; keep STOP and inspect")
        self.confirm(f"Replace the personal database volume with the pre-migration snapshot. The current volume is kept as {failed}.",
                     "rollback")
        self.state["rolling_back"] = True                # from here only rollback may continue, never run
        self.save()
        self.stop_db()
        if not self.state.get("failed_copy"):
            if volume_exists(failed):                    # an interrupted copy; the personal volume is still whole
                require(self.own_volume(failed, "FAILED"), f"volume {failed} belongs to something else")
                run("docker", "volume", "rm", failed)
            self.state["failed_copy"] = self.copy_volume(self.t["volume"], failed, "FAILED")
            self.save()
        self.helper("find /to -mindepth 1 -delete; cp -a /from/. /to/; sync", f"{snapshot['volume']}:/from:ro", f"{self.t['volume']}:/to")
        require(self.volume_digest(self.t["volume"]) == snapshot["digest"], "the restored volume differs from the snapshot")
        self.start_db()
        archive = self.result("BACKUP")["archive"]
        captured = self.R["read_capture"](archive, self.stage.capture)
        live = self.R["reader"](self.container)
        require(live(self.stage.schema) == "t" and self.R["inventory"](live)
                == (captured["columns"], captured["fingerprints"], captured["sequences"])
                and json.loads(live("SELECT beta.cutover_baseline();")) == captured["baseline"],
                "the restored database differs from the backup capture")
        self.stop_db()
        self.state["rolled_back"], self.state["rolling_back"] = True, False
        self.save()


def operation_lock():
    """The lock personal-operate.py holds while the bot runs or a renewal is made."""
    lock = open(os.open(STATE / "operation.lock", os.O_RDWR | os.O_CREAT, 0o600), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Stop("the bot or another session is running; stop it first") from None
    require((STATE / "operator/STOP").exists(), "STOP is not in place; stop the bot first")
    require(not (STATE / "autostart.json").exists(),     # a restart in between would start the earlier release
            "the background run is switched on; run personal-operate.py disable first")
    return lock


def attempts(revision):
    """(number, plan path, state) of this revision's attempts so far, oldest first."""
    for number in range(1, 100):
        work = STATE / f"m2-release-{revision[:12]}{f'-attempt-{number}' if number > 1 else ''}"
        if not work.exists():
            return
        progress = work / "progress.json"
        yield number, work / "session-plan.json", (json.loads(progress.read_bytes()) if progress.exists() else
                                                   dict(done=[], started=None, results={}))


def next_attempt(revision):
    """(the plan to run now, whether its cutover already began). Before the cutover an interrupted attempt is not continued: the bot may have been used since, so
    a new one starts with a new backup, without the migration if that was applied. From the cutover on the same one goes on."""
    earlier, migrated = list(attempts(revision)), False
    for _, path, state in earlier:
        if state.get("rolled_back"):
            migrated = False
            continue
        require("PARK" not in state["done"], "this release is already installed")
        require(not state.get("rolling_back"), "a rollback was interrupted; run rollback again")
        require(state["started"] != "MIGRATE", "the migration was interrupted or failed; run rollback, then upgrade again")
        if state["started"] == "CUTOVER" or "CUTOVER" in state["done"]:
            return path, True
        migrated = migrated or "MIGRATE" in state["done"]
    target = personal_target(len(earlier) + 1)
    code_only = migrated or not database_changed(target["operator_root"])
    raw = render(target, 72, scope=CODE_SCOPE if code_only else upgrade_scope(target), migrated=migrated)
    work = Path(target["work"])
    work.mkdir(mode=0o700)
    _atomic_write(work, "session-plan.json", raw)
    return work / "session-plan.json", False


def rollback_plan(revision):
    """The attempt whose migration is to be undone."""
    for _, path, state in reversed(list(attempts(revision))):
        if not state.get("rolled_back") and (state["started"] == "MIGRATE" or "MIGRATE" in state["done"]):
            return path
    raise Stop("nothing to roll back: the personal database was not changed")


def upgrade(ask=input, unlock=None):
    """The whole upgrade under one typed word. The caller holds the operation lock."""
    revision = run("git", "-C", str(REPO), "rev-parse", "HEAD")
    print(f"Upgrade the personal installation to release {revision[:12]}, then renew the approval for 35 days.\n"
          "It makes an encrypted backup and proves that the backup restores. If the release changes the database, it first tries\n"
          "the change on a copy, keeps a copy of the current database, and checks that every existing row stays the same.\n"
          "It stops at the first problem. Nothing is sent. It takes about ten minutes.")
    require(ask("Type upgrade to continue: ").strip() == "upgrade", "not started")
    for _ in range(3):
        path, begun = next_attempt(revision)
        pin = sha256(path.read_bytes()).hexdigest()
        session = Session(approved(path, pin, late=begun), pin, unlock=unlock,
                          ask=lambda text: (print(text.rsplit("\n", 1)[0]), text.rsplit("Type ", 1)[1].split()[0])[1])
        if begun:                               # settle the recorded cutover at any time, but start no other from an old backup
            session.window, session.new_cutover = lambda: None, again
        try:
            session.execute()
            return session
        except Again:
            session.lock.close()
    raise Stop("the upgrade could not be finished")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("upgrade", help="plan and run in one step, after the owner types upgrade")
    p = sub.add_parser("plan")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--hours", type=float, default=72)
    q = sub.add_parser("run")
    q.add_argument("--plan", type=Path, required=True)
    q.add_argument("--approve", required=True, help="the owner-approved SHA-256 of the plan file")
    q = sub.add_parser("rollback")
    q.add_argument("--plan", type=Path, help="default: the plan `upgrade` wrote")
    q.add_argument("--approve")
    args = parser.parse_args(argv)
    os.umask(0o077)
    os.chdir(REPO)
    if args.action == "plan":
        require(not run("git", "status", "--porcelain"), "render from a clean checkout of the release revision")
        require(0 < args.hours * 3600 <= MAX_WINDOW, "the window is at most 72 hours")
        target = personal_target()
        raw = render(target, args.hours, scope=upgrade_scope(target) if database_changed(target["operator_root"]) else CODE_SCOPE)
        private_file(args.out, raw)
        print("Changed files:", *file_names(json.loads(raw)["files"]), sep="\n  ")
        print(f"Plan {args.out}\nApproval SHA-256 {sha256(raw).hexdigest()}\nNothing was started or changed.")
        return
    lock = operation_lock()                     # held until this program ends
    if args.action == "upgrade":
        require(not run("git", "status", "--porcelain"), "run it from a clean checkout of the release revision")
        helper = runpy.run_path(str(REPO / "scripts/with-recovery-key.py"), run_name="upgrade_unlock")
        upgrade(unlock=lambda: helper["unwrap"]().encode())
        print("Upgrade complete. STOP is in place. Start the bot as usual; the new approval opens within ten minutes.")
        return
    if args.action == "rollback" and args.plan is None:
        args.plan = rollback_plan(run("git", "-C", str(REPO), "rev-parse", "HEAD"))
        args.approve = sha256(args.plan.read_bytes()).hexdigest()
    session = Session(approved(args.plan, args.approve, late=args.action == "rollback"), args.approve)
    if args.action == "rollback":
        session.rollback()
        print("PASS rollback: the database equals its pre-migration backup and is stopped. STOP is in place.")
        return
    session.execute()
    print("PASS upgrade session: the release is parked and STOP is in place.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("STOPPED by the owner. STOP is in place; run the same command to continue.") from None
    except Exception as error:  # one sanitized line; evidence stays in the private session directory
        detail = str(error) if isinstance(error, (Stop, ValueError, RuntimeError)) else ""
        raise SystemExit(f"STOPPED ({type(error).__name__}) {detail}\nSTOP is in place. Nothing is retried automatically.") from None
