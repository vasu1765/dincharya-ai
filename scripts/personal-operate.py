#!/usr/bin/env python3
"""Regular personal operation of the installed release. Owner-run; docs/engineering/M2-EXIT.md has the command.

  check   read only: show whether operation can start, and until when.
  start   after the owner types `start`: maintenance when due, then the runtime, until Ctrl+C or the approval ends.

It adds no release logic. The runtime is the installed release's daily-host.sh; maintenance is its encrypted backup and its
journal scrub, without which the runtime stops itself after 24 hours. Maintenance runs at 03:30 IST with the runtime stopped.
STOP is absent only while the runtime runs, and is put back however this program ends. An uncertain delivery ends operation:
it is never retried."""
from datetime import datetime, timedelta, timezone
import fcntl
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


class Installation:
    """The installed release, from the configuration its own release session wrote."""

    def __init__(self):
        revision = json.loads((STATE / "operator/approval.json").read_bytes())["revision"]
        self.work = STATE / f"m2-release-{revision[:12]}"
        self.config = json.loads((self.work / "l3-config.json").read_bytes())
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


def operate(it, clock=time.time, pause=time.sleep):
    opens, ends = it.approval()
    if not opens <= clock() < ends:
        raise Halt("the seven-day approval is not open; a renewal session is needed")
    failures = 0
    it.put_stop()
    it.start_db()
    while True:
        park(it)
        now = clock()
        if now >= ends:
            return say("The seven-day approval has ended. Operation stopped; STOP is in place.")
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
    if argv not in (["check"], ["start"]):
        sys.exit("usage: personal-operate.py check | start")
    it = Installation()
    opens, ends = it.approval()
    age = (time.time() - it.scrubbed()) / 3600
    print(f"Release {it.config['revision'][:12]}. Approval {datetime.fromtimestamp(opens, IST):%d %b %H:%M} to "
          f"{datetime.fromtimestamp(ends, IST):%d %b %Y %H:%M} IST. Last journal check {age:.1f} h ago. "
          f"STOP {'present' if os.path.lexists(it.stop) else 'ABSENT'}.")
    if argv == ["check"]:
        print("Health:", it.health())
        return 0
    lock = it.lock = open(os.open(it.work / "operation.lock", os.O_RDWR | os.O_CREAT, 0o600), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("Operation is already running in another terminal.")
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
