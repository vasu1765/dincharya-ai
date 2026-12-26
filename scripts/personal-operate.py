#!/usr/bin/env python3
"""Regular personal operation of the installed release. Owner-run; docs/engineering/M2-EXIT.md has the command.

  check   read only: show whether operation can start, and until when.
  start   after the owner types `start`: maintenance when due, then the runtime, until Ctrl+C or the approval ends.
  renew   after the owner types `renew`: a new seven-day approval for the same release, with operation stopped. It is the
          installed release's own code-only session (backup, verified restore, journaled cutover) with one approval.
          Run it again to continue after an interruption.

It adds no release logic. The runtime is the installed release's daily-host.sh; maintenance is its encrypted backup and its
journal scrub, without which the runtime stops itself after 24 hours. Maintenance runs at 03:30 IST with the runtime stopped.
STOP is absent only while the runtime runs, and is put back however this program ends. An uncertain delivery ends operation:
it is never retried."""
from datetime import datetime, timedelta, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import time

IST = timezone(timedelta(hours=5, minutes=30))
STATE = Path.home() / ".local/state/dincharya-personal"
DAY = 86400
PAUSE, STABLE, MAX_FAILURES = 60, 600, 5


class Halt(Exception):
    """Operation ends here; STOP goes back."""


def say(text):
    print(f"{datetime.now(IST):%d %b %H:%M:%S} IST  {text}", flush=True)


def next_maintenance(now):
    local = datetime.fromtimestamp(now, IST)
    due = local.replace(hour=3, minute=30, second=0, microsecond=0)
    return (due if due > local else due + timedelta(days=1)).timestamp()


def current_session(revision, renewing=False):
    """(work directory, configuration) of the session that wrote the approval now in force: the release or a renewal.
    A renewal interrupted in its last step has written the approval but not its configuration; only `renew` goes on then."""
    pin = sha256((STATE / "operator/approval.json").read_bytes()).hexdigest()
    for work in sorted(STATE.glob(f"m2-release-{revision[:12]}*")):
        if (work / "l3-config.json").exists():
            config = json.loads((work / "l3-config.json").read_bytes())
            launch = Path(config["env_file"]).parent / "launch-custody/launch.json"
            if json.loads(launch.read_bytes())["approval_sha256"] == pin:
                return work, config
    for progress in STATE.glob(f"m2-release-{revision[:12]}-renewal-*/progress.json"):
        done = json.loads(progress.read_bytes())["done"]
        if "CUTOVER" in done and "PARK" not in done:
            if renewing:                        # the unfinished plan already holds every location
                work = STATE / f"m2-release-{revision[:12]}"
                return work, json.loads((work / "l3-config.json").read_bytes())
            raise Halt("a renewal was interrupted; run renew again to finish it")
    raise Halt("no completed release or renewal session matches the approval")


class Installation:
    """The installed release, from the configuration its own release session wrote."""

    def __init__(self, renewing=False):
        revision = json.loads((STATE / "operator/approval.json").read_bytes())["revision"]
        self.work, self.config = current_session(revision, renewing)
        self.release = Path.home() / f"dincharya-release-{revision[:12]}"
        self.root, self.db = Path(self.config["operator_root"]), self.config["db_container"]
        self.stop, self.chain = self.root / "STOP", STATE / "m2-stage1/replacement-0031"
        self.custody = Path(self.config["env_file"]).parent / "launch-custody"
        os.chdir(self.release)
        sys.path[:0] = [str(self.release), str(self.release / "scripts")]
        self.tools = runpy.run_path("scripts/rehearse-release-migration.py", run_name="personal_operate")
        self.child, self.stopping, self.lock = None, False, None

    def run(self, *command, **kw):
        return subprocess.run(command, check=True, capture_output=True, text=True, timeout=120, **kw).stdout.strip()

    def approval(self):
        value = json.loads((self.root / "approval.json").read_bytes())
        head, dirty = self.run("git", "rev-parse", "HEAD"), self.run("git", "status", "--porcelain")
        if not (head == value["revision"] == self.config["revision"]) or dirty:
            raise Halt("the installed release checkout and the approval do not match")
        return value["start"], value["end"]

    def scrubbed(self):
        return json.loads((self.chain / "journal-parent/authority/segments.json").read_bytes())["scrubbed_ns"] / 1e9

    def start_db(self):
        self.run("docker", "start", self.db)
        for _ in range(40):
            if self.run("docker", "inspect", "-f", "{{.State.Health.Status}}", self.db) == "healthy":
                return
            time.sleep(3)
        raise Halt("the database did not become healthy")

    def health(self):
        with open("scripts/daily-health.sh", "rb") as script:
            out = subprocess.run(["docker", "exec", "-i", self.db, "bash", "-s"], stdin=script, check=True,
                                 capture_output=True, timeout=60).stdout
        return json.loads(out)

    def put_stop(self):
        if not os.path.lexists(self.stop):
            os.close(os.open(self.stop, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))

    def maintain(self):
        spool = self.work / "daily-backups"
        spool.mkdir(mode=0o700, exist_ok=True)
        self.tools["backup"](self.release, self.db, spool, self.config["recipient_pem"], self.config["recipient_sha256"])
        self.tools["scrub"](self.db, self.root, self.chain / "journal-parent/authority", self.chain / "tip", self.custody)

    def launch(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        with open(os.open(self.work / "operation.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "wb") as log:
            self.child = subprocess.Popen(
                ["bash", "scripts/daily-host.sh", self.config["revision"], self.config["env_file"], "daily",
                 self.config["custody_sha256"]], env=dict(env, DINCHARYA_MODEL_MODE="mock"), stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                pass_fds=(self.lock.fileno(),))      # the lock lasts as long as this runtime, not only this program
        return self.child


def park(it):
    """STOP back, runtime gone, nothing uncertain."""
    it.put_stop()
    if it.child is not None:
        it.child.wait(120)
        it.child = None
    for _ in range(20):
        health = it.health()
        if not (health["poller"] or health["worker"]):
            break
        time.sleep(3)
    else:
        raise Halt("a runtime is still running; STOP is in place")
    if health["uncertain"] or health["ui_unsettled"]:
        raise Halt(f"a delivery needs inspection: {health}")


def renewal_target(it, tool, number):
    """Every location comes from the installed release's own sessions. Only the two output directories are new."""
    revision, config = it.config["revision"][:12], it.config
    # Release 902282c has no migration_record; its one migration was made by the session of the release before it.
    migration = (tool["migration_record"]() if "migration_record" in tool else
                 json.loads((STATE / f"m2-release-{tool['INSTALLED']}/progress.json").read_bytes())["results"]["MIGRATE"]["record"])
    base = STATE / "m2-stage1"
    return dict(
        container=it.db, volume="dincharya_personal_pg17", network="dincharya-personal_private", operator_root=str(it.root),
        journal=str(it.chain / "journal-parent/authority"), tip=str(it.chain / "tip"), receipts=str(base / "receipts"),
        custody_source=str(it.custody), reviewer_passfile=str(base / "reviewer/personal_cutover_reviewer.pgpass"),
        executor_passfile=str(base / "executor/personal_cutover_executor.pgpass"), bootstrap=str(STATE / "admin/pg-bootstrap"),
        migration=migration,
        **{name: config[name] for name in ("recipient_pem", "recipient_sha256", "recovery_key", "recovery_key_sha256")},
        work=str(STATE / f"m2-release-{revision}-renewal-{number}"), renewal=str(it.chain / f"renewal-{revision}-{number}"))


def renewal_plan(it, tool, now):
    """(plan path, digest) of the renewal to run: an unfinished one, or a new one."""
    revision = it.config["revision"][:12]
    for number in range(1, 1000):
        work = STATE / f"m2-release-{revision}-renewal-{number}"
        path = work / "renewal-plan.json"
        if path.exists():
            raw, progress = path.read_bytes(), work / "progress.json"
            state = json.loads(progress.read_bytes()) if progress.exists() else dict(done=[], started=None)
            if "PARK" in state["done"]:
                continue
            if now < json.loads(raw)["expires"]:
                return path, sha256(raw).hexdigest()
            if state["started"] == "CUTOVER" or "CUTOVER" in state["done"]:
                raise Halt(f"renewal {number} stopped during its cutover and has expired; it needs inspection")
            continue                            # expired before it changed anything
        if work.exists():
            continue
        raw = tool["render"](renewal_target(it, tool, number), 24, scope=tool["CODE_SCOPE"])
        work.mkdir(mode=0o700)
        draft = work / "renewal-plan.tmp"
        with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(raw)
        os.replace(draft, path)                 # an interruption leaves a complete plan or none
        return path, sha256(raw).hexdigest()
    raise Halt("too many renewals of this release")


def renew(it, unlock, ask=input, clock=time.time):
    it.approval()                               # the checkout, the approval and the installed configuration agree
    it.put_stop()
    it.start_db()
    park(it)
    tool = runpy.run_path(str(it.release / "scripts/upgrade-session.py"), run_name="personal_renewal")
    if ask("Renew the approval of this same release for seven days from today. This makes an encrypted backup, checks "
           "that it restores, and records the renewal. It takes a few minutes. Nothing is sent. Type renew: ").strip() != "renew":
        raise Halt("not renewed")
    path, digest = renewal_plan(it, tool, clock())
    session = tool["Session"](tool["approved"](path, digest), digest, ask=lambda text: (print(text.rsplit("\n", 1)[0]), "cutover")[1],
                              unlock=unlock)
    session.execute()
    end = json.loads((it.root / "approval.json").read_bytes())["end"]
    say(f"Renewed until {datetime.fromtimestamp(end, IST):%d %b %Y %H:%M}. STOP is in place. Run start to continue.")


def operate(it, clock=time.time, pause=time.sleep):
    opens, ends = it.approval()
    if clock() < opens <= clock() + 900:        # a renewal opens ten minutes after its cutover
        say(f"The new approval opens at {datetime.fromtimestamp(opens, IST):%H:%M}. Waiting.")
        while clock() < opens and not it.stopping:
            pause(1)
    if it.stopping:
        raise Halt("stopped by you")
    if not opens <= clock() < ends:
        raise Halt("the seven-day approval is not open; run renew")
    failures = 0
    it.put_stop()
    it.start_db()
    while True:
        park(it)
        now = clock()
        if now >= ends:
            return say("The seven-day approval has ended. Operation stopped; STOP is in place. Run renew, then start.")
        # One check since the last 03:30 always lasts until the next one: the runtime's own limit is 24 hours.
        due = next_maintenance(now)
        if it.scrubbed() < due - DAY:
            it.maintain()
            say("Maintenance done: encrypted backup and journal check.")
        if it.stopping:
            raise Halt("stopped by you")
        if clock() >= min(due, ends):       # maintenance itself can pass a deadline
            continue
        it.stop.unlink()
        child, began = it.launch(), clock()
        say(f"Running. Next maintenance {datetime.fromtimestamp(due, IST):%d %b %H:%M}. "
            f"Approval ends {datetime.fromtimestamp(ends, IST):%d %b %H:%M}.")
        while child.poll() is None and not it.stopping and clock() < min(due, ends):
            pause(1)
        if child.poll() is None or it.stopping or clock() >= min(due, ends):
            continue
        it.put_stop()
        failures = 1 if clock() - began >= STABLE else failures + 1
        say(f"The runtime stopped by itself (exit {child.returncode}, attempt {failures} of {MAX_FAILURES}).")
        if failures >= MAX_FAILURES:
            raise Halt("the runtime keeps stopping; see operation.log")
        again = clock() + PAUSE
        while clock() < again and not it.stopping:
            pause(1)


def main(argv):
    if argv not in (["check"], ["start"], ["renew"]):
        sys.exit("usage: personal-operate.py check | start | renew")
    helper = runpy.run_path(str(Path(__file__).resolve().with_name("with-recovery-key.py")), run_name="operate_unlock")
    lock = None
    if argv != ["check"]:                       # before the configuration is chosen: a renewal replaces it
        lock = open(os.open(STATE / "operation.lock", os.O_RDWR | os.O_CREAT, 0o600), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("Operation is already running in another terminal.")
    try:
        it = Installation(renewing=argv == ["renew"])
    except Halt as exc:
        sys.exit(f"Stopped: {exc}.")
    it.lock = lock
    opens, ends = it.approval()
    age = (time.time() - it.scrubbed()) / 3600
    print(f"Release {it.config['revision'][:12]}. Approval {datetime.fromtimestamp(opens, IST):%d %b %H:%M} to "
          f"{datetime.fromtimestamp(ends, IST):%d %b %Y %H:%M} IST. Last journal check {age:.1f} h ago. "
          f"STOP {'present' if os.path.lexists(it.stop) else 'ABSENT'}.")
    if argv == ["check"]:
        print("Health:", it.health())
        return 0
    if argv == ["renew"]:
        os.umask(0o077)
        try:
            renew(it, unlock=lambda: helper["unwrap"]().encode())
            return 0
        except KeyboardInterrupt:
            say("Interrupted. STOP is in place. Run renew again to continue.")
        except Exception as exc:                # the session's own refusals are safe to show; anything else is only named
            known = isinstance(exc, (Halt, ValueError, RuntimeError)) or type(exc).__name__ == "Stop"
            say(f"Stopped: {exc if known else type(exc).__name__}. STOP is in place. Run renew again to continue.")
        return 1
    if ends - time.time() < 2 * DAY:
        print("The approval ends in less than two days. You can run renew first.")
    if input("The bot will answer you and send your reminders until you press Ctrl+C. Type start: ").strip() != "start":
        sys.exit("Not started.")

    def interrupted(*_):         # only a flag, so it can interrupt neither a launch nor putting STOP back
        it.stopping = True

    for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, interrupted)
    try:
        operate(it)
        return 0
    except Halt as exc:
        say(f"Stopped: {exc}.")
        return 1
    except Exception as exc:     # never print command lines or database output
        say(f"Stopped: {type(exc).__name__}. See operation.log.")
        return 1
    finally:
        it.put_stop()
        if it.child is not None:
            try:
                it.child.wait(120)
            except subprocess.TimeoutExpired:
                say("The runtime is still closing. STOP is in place.")
        say("STOP is in place.")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
