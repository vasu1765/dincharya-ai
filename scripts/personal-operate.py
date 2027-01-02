#!/usr/bin/env python3
"""Regular personal operation of the installed release. Owner-run; docs/engineering/M2-EXIT.md has the command.

  enable  after the owner types `enable`: operation in the background, now and after every Windows login, until `disable`
          or the approval ends. A shortcut in the owner's Windows Startup folder runs `run`; its windowless wslg.exe also
          keeps WSL alive. No administrator rights and no service.
  disable stop the operation, put STOP back and remove the shortcut.
  status  read only, works without Docker: running or not, last maintenance, end of the approval, last reason for stopping.
  check   read only: status of the installation and the database.
  start   after the owner types `start`: the same operation in this terminal, until Ctrl+C or the approval ends.
  renew   after the owner types `renew`: a new 35-day approval for the same release. It stops the operation first, and
          an enabled operation goes on by itself afterwards. It is the installed release's own code-only session (backup,
          verified restore, journaled cutover) with one approval. Run it again to continue after an interruption.
  run     what the shortcut starts; does nothing unless enabled.

It adds no release logic. The runtime is the installed release's daily-host.sh; maintenance is its encrypted backup and its
journal scrub, without which the runtime stops itself after 24 hours. Maintenance runs at 03:30 IST with the runtime stopped.
STOP is absent only while the runtime runs, and is put back however this program ends; after a power loss `run` puts it back
first. Once a week, after that maintenance, a new encrypted backup is restored into a disposable database and compared with the
personal one. A failed check never holds back reminders: `status` and a Windows message report it, and it is repeated every
night. The background run also shows a Windows message when the approval ends soon and when it stopped by itself. A stop that needs the
owner is also told once in Telegram. Five failures in a row or a STOP placed by someone else ends operation: the background run then
stays off until the owner types `enable`. A held delivery, a shutdown, or Docker, the internet or Telegram being away, does not.
The service for the app (personal-api.py) starts beside the bot if the owner switched it on, and ends with disable and renew.
After a start, the newest nightly backup is copied outside the laptop if the owner set that up; docs/engineering/M6-RELIABILITY.md."""
from datetime import datetime, timedelta, timezone
import fcntl
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import runpy
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

IST = timezone(timedelta(hours=5, minutes=30))
STATE = Path.home() / ".local/state/dincharya-personal"
DAY = 86400
PAUSE, STABLE, MAX_FAILURES = 60, 600, 5
NO_TELEGRAM, AWAY = 75, (15, 30, PAUSE)        # the runtime's exit code for it, and the waits after one, two, and more in a row
WEEK, WARN = 7 * DAY, 5 * DAY
ENDED = "the approval has ended; run renew"
DOCKER_WAIT = 3600          # Docker Desktop and the database after a login


class Halt(Exception):
    """Operation ends here; STOP goes back."""


class OwnStop(Halt):
    """Someone placed STOP by hand: nothing to tell."""


class Again(Exception):
    """An interrupted cutover was undone; make a new renewal."""


def say(text):
    try:
        print(f"{datetime.now(IST):%d %b %H:%M:%S} IST  {text}", flush=True)
    except OSError:                             # a closed terminal or a full disk must not decide about STOP
        pass


def when(moment):
    return f"{datetime.fromtimestamp(moment, IST):%d %b %H:%M}"


def read_json(name):
    try:
        return json.loads((STATE / name).read_bytes())
    except (FileNotFoundError, ValueError):
        return None


def write_json(name, value):
    draft = STATE / (name + ".tmp")
    with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        json.dump(value, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(draft, STATE / name)


def autostart():
    """What the owner wants of the background run: on, renewing (it goes on afterwards), halted (needs `enable`), or off."""
    return (read_json("autostart.json") or {}).get("state", "off")


def set_autostart(state):
    if state == "off":
        (STATE / "autostart.json").unlink(missing_ok=True)
    else:
        write_json("autostart.json", dict(state=state))


def put_stop(path):
    try:
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        pass


def take_lock(seconds=3, stopping=False):
    """The one operation lock, or None. `stopping` ends whoever holds it: every runtime and its supervisor obey STOP."""
    lock = open(os.open(STATE / "operation.lock", os.O_RDWR | os.O_CREAT, 0o600), "w")
    until = time.monotonic() + seconds
    while True:
        if stopping:                            # again each time: a launch may just have lifted it
            put_stop(STATE / "operator/STOP")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return lock
        except OSError:
            if time.monotonic() >= until:
                lock.close()
                return None
        time.sleep(0.5)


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
                last = max(STATE.glob(f"m2-release-{revision[:12]}*/l3-config.json"), key=lambda path: path.stat().st_mtime)
                return last.parent, json.loads(last.read_bytes())
            raise Halt("a renewal was interrupted; run renew again to finish it")
    raise Halt("no completed release or renewal session matches the approval")


def refuse_unfinished_upgrade():
    """The database may be half changed, or using the bot would make going back impossible."""
    for progress in STATE.glob("m2-release-*/progress.json"):
        state = json.loads(progress.read_bytes())
        if not state.get("rolled_back") and (state.get("rolling_back") or state["started"] == "MIGRATE"):
            raise Halt("an upgrade stopped while changing the database; finish its rollback first")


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
        self.child, self.lock, self.background, self.asked, self.began = None, None, False, False, time.time()
        self.failing, self.copying = None, threading.Lock()

    @property
    def stopping(self):
        """A signal, or for the background run also `disable` or `renew` in another terminal."""
        return self.asked or self.background and autostart() != "on"

    def note(self, state, reason=None):
        """For `status`. The last reason for stopping stays until the next one."""
        last = read_json("operation-status.json") or {}
        kept = dict(reason=reason, stopped=time.time()) if reason else {k: last.get(k) for k in ("reason", "stopped")}
        try:
            write_json("operation-status.json", dict(kept, state=state, at=time.time(), began=self.began,
                                                     background=self.background, pid=os.getpid()))
        except OSError:
            pass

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
            if self.stopping:
                raise Halt("stopped by you")
            time.sleep(3)
        raise Halt("the database did not become healthy")

    def ready(self):
        """Docker answers and the database is started and healthy."""
        try:
            self.start_db()
            return True
        except (Halt, OSError, subprocess.SubprocessError):     # Docker's command itself is absent until Docker Desktop runs
            return False

    def db_up(self):
        """Without starting it. A restart of Docker leaves the database container stopped."""
        try:
            return self.run("docker", "inspect", "-f", "{{.State.Health.Status}}", self.db) == "healthy"
        except (OSError, subprocess.SubprocessError):
            return False

    def stop_leftover(self):
        """An application container whose launcher is gone, for example after WSL ended without Docker. We hold the lock, so
        nobody supervises it; it may not see STOP. It gets the ordinary signal to finish."""
        left = self.run("docker", "ps", "-q", "--filter", "label=com.docker.compose.project=dincharya-personal",
                        "--filter", "label=com.docker.compose.service=operator").split()
        if left:
            say("Stopping a runtime left over from before.")
            self.run("docker", "stop", "-t", "60", *left)

    def online(self):
        try:
            socket.create_connection(("api.telegram.org", 443), 5).close()
            return True
        except OSError:
            return False

    def app_on(self):
        """The owner switched the app's service on. The bot then also works without the internet."""
        return (STATE / "api/enabled").exists()

    def health(self):
        with open("scripts/daily-health.sh", "rb") as script:
            out = subprocess.run(["docker", "exec", "-i", self.db, "bash", "-s"], stdin=script, check=True,
                                 capture_output=True, timeout=60).stdout
        return json.loads(out)

    def put_stop(self):
        put_stop(self.stop)

    def maintain(self):
        spool = self.work / "daily-backups"
        spool.mkdir(mode=0o700, exist_ok=True)
        self.tools["backup"](self.release, self.db, spool, self.config["recipient_pem"], self.config["recipient_sha256"])
        self.tools["scrub"](self.db, self.root, self.chain / "journal-parent/authority", self.chain / "tip", self.custody)

    def restore_check(self, unlock=None, migration=None):
        """(rows, tables) of a new encrypted backup that restored into a disposable, networkless database exactly as the parked
        personal one is now. The recovery passphrase comes from Windows, as for a renewal. The backup is kept."""
        previous = os.umask(0o077)              # the login shell's default is not private enough for the backup tools
        try:
            return self._restore_check(unlock, migration)
        finally:
            os.umask(previous)

    def _restore_check(self, unlock, migration):
        if unlock is None:
            unlock = runpy.run_path("scripts/with-recovery-key.py", run_name="operate_unlock")["unwrap"]
        if migration is None:
            migration = runpy.run_path("scripts/upgrade-session.py", run_name="operate_session")["migration_record"]()
        left = self.run("docker", "ps", "-aq", "--filter", f"label={self.tools['LABEL']}", "--filter", "status=exited").split()
        if left:                                # a disposable database that a shutdown left behind
            self.run("docker", "rm", *left)
        spool = self.work / "weekly-backups"
        spool.mkdir(mode=0o700, exist_ok=True)
        pins = {k: self.config[k] for k in ("recipient_pem", "recipient_sha256")}
        digest, capture, *_ = self.tools["capture"](self.db, spool, *pins.values(), self.root, self.release, schema="release",
                                                    migration=migration)
        now = int(time.time())
        plan = dict(pins, revision=self.config["revision"], operator_root=str(self.root), opens=now - 300, expires=now + 600,
                    archive_root=str(spool), archive_sha256=digest, capture_sha256=capture,
                    **{k: self.config[k] for k in ("recovery_key", "recovery_key_sha256")})
        with tempfile.TemporaryDirectory(dir=self.work) as out:
            done = self.tools["verify_restore"](plan, Path(out), unlock().encode())
        return done["rows"], done["tables"]

    def tell(self, text):
        """A Windows message for the background run, which nobody watches. Nothing depends on it."""
        if self.background:
            text = text.replace("'", "''")
            try:
                subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                                  f"(New-Object -ComObject WScript.Shell).Popup('{text}', 28800, 'Dincharya', 4144)"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                pass

    def publish(self):
        """The facts for /status, in a folder the bot can only read. The bot works without them."""
        try:
            copied = read_json("backup-copy-status.json") if (STATE / "backup-copy.json").exists() else None
            checked = read_json("restore-check.json") or {}
            facts = dict(maintenance=self.scrubbed(), check=checked.get("at"), passed=checked.get("passed"),
                         **({"copy": {k: copied.get(k) for k in ("at", "passed")}} if copied else {}))
            draft = self.root / "host-status.tmp"
            with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
                json.dump(facts, out)
            os.replace(draft, self.root / "host-status.json")
            if (STATE / "api").is_dir():        # the app's service reads no file of the bot
                write_json("api/host-status.json", dict(facts, approval_end=read_json("operator/approval.json")["end"]))
        except Exception as exc:
            say(f"The facts for /status were not written: {type(exc).__name__}.")

    def app_service(self, action):
        """personal-api.py start or stop: the service for the phone beside the bot, if the owner switched it on. The bot neither waits
        for its start nor depends on it. A start under way keeps the operation lock, so `disable` and `renew` stop it afterwards."""
        try:
            script = self.release / "scripts/personal-api.py"
            if not script.exists() or not (STATE / ("api/enabled" if action == "start" else "api")).exists():
                return
            with open(os.open(STATE / "api/service.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as log:
                service = subprocess.Popen([sys.executable, "-B", str(script), action, "--auto"], stdin=subprocess.DEVNULL, stdout=log,
                                           stderr=subprocess.STDOUT, start_new_session=True,
                                           pass_fds=(self.lock.fileno(),) if self.lock else ())
            if action == "stop" and service.wait(90):
                raise OSError
        except Exception as exc:
            say(f"The service for the app did not {action}: {type(exc).__name__}. The bot is not affected.")

    def notify(self, problem, text):
        notify(self.root, problem, text)

    def copy_backup(self):
        """The newest nightly backup, which is encrypted, outside the laptop. Off without backup-copy.json. Each backup is tried once;
        the next night is the next try. Nothing depends on it."""
        try:
            if not (STATE / "backup-copy.json").exists():
                return
            newest = max((self.work / "daily-backups").glob("*.cms"), key=lambda path: path.stat().st_mtime, default=None)
            last = read_json("backup-copy-status.json") or {}
            if newest is None or last.get("archive") == newest.name:
                return
            last.update(archive=newest.name, at=time.time())
            try:
                setup = read_json("backup-copy.json")
                subprocess.run([sys.executable, "-B", "scripts/daily-drive-upload.py", str(newest), "--config", setup["config"],
                                "--folder", setup["folder"], "--rclone", setup["rclone"]], check=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2400)
                last["passed"] = last["at"]
                say("The newest backup was copied outside the laptop.")
            except Exception as exc:
                say(f"The copy of the backup outside the laptop FAILED: {type(exc).__name__}. The next nightly backup is tried again.")
                self.notify(f"backup copy since {last.get('passed')}", "The copy of your backup outside the laptop failed. The backup on "
                            "the laptop was made, the bot goes on, and the next copy is tried after the next nightly backup. "
                            "/status shows when it passes.")
            write_json("backup-copy-status.json", last)
            self.publish()
        except Exception as exc:
            say(f"The copy of the backup was not recorded: {type(exc).__name__}.")

    def launch(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        with open(os.open(self.work / "operation.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "wb") as log:
            self.child = subprocess.Popen(
                ["bash", "scripts/daily-host.sh", self.config["revision"], self.config["env_file"], "daily",
                 self.config["custody_sha256"]], env=dict(env, DINCHARYA_MODEL_MODE="mock"), stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                pass_fds=(self.lock.fileno(),))      # the lock lasts as long as this runtime, not only this program
        return self.child


def notify(root, problem, text):
    """One Telegram message to the owner per problem, also after a restart. Nothing depends on it. One that certainly was not sent waits
    in the same file, as its text and time; see send_waiting()."""
    try:
        with open(os.open(STATE / "health-notices.lock", os.O_RDWR | os.O_CREAT, 0o600), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)    # two threads or two runs may tell at the same time
            sent = read_json("health-notices.json") or {}
            waiting = sent.get(problem)
            if waiting is not None and not isinstance(waiting, dict):
                return
            waiting = waiting or dict(at=time.time(), text=text)
            approval = json.loads((root / "approval.json").read_bytes())
            token = (root / "bot.key").read_text().strip()
            write_json("health-notices.json", {**sent, problem: time.time()})      # first, so it is never sent twice
            if not telegram(token, approval["owner"], text):
                write_json("health-notices.json", {**sent, problem: waiting})
    except Exception as exc:                # the address of a failed request holds the token: only the type
        say(f"A Telegram message about the operation may not have arrived: {type(exc).__name__}.")


def send_waiting(root):
    """Try again what certainly was not sent. True when nothing waits any more."""
    def waiting():
        return {k: v for k, v in (read_json("health-notices.json") or {}).items() if isinstance(v, dict)}

    for problem, notice in waiting().items():
        notify(root, problem, f"{when(notice['at'])}: {notice['text']}")
    return not waiting()


def wait_to_tell():
    """After the end of a background run, without the operation lock: until the connection is back, or the owner made a new choice."""
    wanted = autostart()
    while not send_waiting(STATE / "operator") and autostart() == wanted:
        time.sleep(60)


def telegram(token, owner, text):
    """False when Telegram certainly did not take the message. An unknown outcome raises."""
    silent = datetime.fromtimestamp(time.time(), IST).hour < 7         # the maintenance runs at 03:30
    line = http.client.HTTPSConnection("api.telegram.org", timeout=10)
    try:
        try:
            line.connect()
        except OSError:                         # no network, no route, no answer: nothing was sent yet
            return False
        line.request("POST", f"/bot{token}/sendMessage", json.dumps(dict(chat_id=owner, text=text, disable_notification=silent)),
                     {"Content-Type": "application/json"})
        status = line.getresponse().status
    finally:
        line.close()
    if status >= 500:
        raise OSError(f"HTTP {status}")
    return status == 200


def tell_problems(it, now, ends):
    """After the start of the runtime and beside it: what needs the owner although the bot runs."""
    send_waiting(it.root)
    if ends - now < WARN:
        it.notify(f"approval {ends}", f"The approval ends {when(ends)}. Run renew before then, or the bot stops.")
    checked = read_json("restore-check.json") or {}
    if checked and checked.get("at") != checked.get("passed"):
        it.notify(f"restore check since {checked.get('passed')}", "The weekly check that your backup can be restored failed "
                  f"{when(checked['at'])}. The bot goes on, and the check is repeated every night. /status shows when it passes.")
    if it.copying.acquire(blocking=False):      # the copy of the start before can still be under way
        try:
            it.copy_backup()
        finally:
            it.copying.release()


def park(it):
    """STOP back, runtime gone. A held delivery stays held and stops nothing."""
    it.put_stop()
    if it.child is not None:
        it.child.wait(120)
        it.child = None
    for attempt in range(20):
        health = it.health()
        if not (health["poller"] or health["worker"]):
            break
        if attempt == 10:                       # it had half a minute to obey STOP
            it.stop_leftover()
        time.sleep(3)
    else:
        raise Halt("a runtime is still running; STOP is in place")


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


def renewal_plan(it, tool):
    """(plan path, digest, whether its cutover already began). Only a begun cutover is continued, also after its plan expired.
    Before that the bot may have been used since, so a new renewal with a new backup is made."""
    revision = it.config["revision"][:12]
    for number in range(1, 1000):
        work = STATE / f"m2-release-{revision}-renewal-{number}"
        path = work / "renewal-plan.json"
        if path.exists():
            raw, progress = path.read_bytes(), work / "progress.json"
            state = json.loads(progress.read_bytes()) if progress.exists() else dict(done=[], started=None)
            if "PARK" in state["done"]:
                continue
            if state["started"] == "CUTOVER" or "CUTOVER" in state["done"]:
                return path, sha256(raw).hexdigest(), True
            continue
        if work.exists():
            continue
        raw = tool["render"](renewal_target(it, tool, number), 24, scope=tool["CODE_SCOPE"])
        work.mkdir(mode=0o700)
        draft = work / "renewal-plan.tmp"
        with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(raw)
        os.replace(draft, path)                 # an interruption leaves a complete plan or none
        return path, sha256(raw).hexdigest(), False
    raise Halt("too many renewals of this release")


def again():
    raise Again


def renew(it, unlock):
    refuse_unfinished_upgrade()
    it.approval()                               # the checkout, the approval and the installed configuration agree
    it.put_stop()
    it.app_service("stop")                      # the renewal demands that nobody else uses the database
    it.start_db()
    park(it)
    tool = runpy.run_path(str(it.release / "scripts/upgrade-session.py"), run_name="personal_renewal")
    for _ in range(3):
        path, digest, begun = renewal_plan(it, tool)
        plan = json.loads(path.read_bytes()) if begun else tool["approved"](path, digest)
        session = tool["Session"](plan, digest, ask=lambda text: (print(text.rsplit("\n", 1)[0]), "cutover")[1], unlock=unlock)
        if begun:                               # settle the recorded cutover at any time, but start no other from an old backup
            session.window, session.new_cutover = lambda: None, again
        try:
            session.execute()
            break
        except Again:
            session.lock.close()
    else:
        raise Halt("the renewal could not be finished")
    end = json.loads((it.root / "approval.json").read_bytes())["end"]
    say(f"Renewed until {datetime.fromtimestamp(end, IST):%d %b %Y %H:%M}. STOP is in place.")


def weekly_check(it, now):
    """The restore check, when the last one that passed is a week old. A failure is recorded and tried again the next night."""
    last = read_json("restore-check.json") or {}
    if now - last.get("passed", 0) < WEEK - DAY / 4:
        return
    it.note("weekly restore check")
    try:
        rows, tables = it.restore_check()
        last = dict(at=now, passed=now, rows=rows, tables=tables)
        say(f"Weekly restore check passed: {rows} rows in {tables} tables.")
    except Exception as exc:                    # never command lines or database output
        if it.stopping:                         # a shutdown or `disable` in the middle proves nothing
            return
        last = dict(last, at=now, problem=type(exc).__name__)
        say(f"Weekly restore check FAILED: {type(exc).__name__}. The nightly backup was made. It is tried again tomorrow.")
        it.tell("The weekly check that your backup can be restored failed. The bot goes on, and the check is repeated every night. "
                "If you see this again tomorrow, ask for help.")
    try:
        write_json("restore-check.json", last)
    except OSError:                             # a full disk: the next night tries again
        pass


def operate(it, clock=time.time, pause=time.sleep):
    it.failing = None                           # an earlier attempt that Docker interrupted says nothing about this one
    refuse_unfinished_upgrade()
    opens, ends = it.approval()
    if clock() < opens <= clock() + 900:        # a renewal opens ten minutes after its cutover
        it.note("waiting for the new approval to open")
        say(f"The new approval opens at {datetime.fromtimestamp(opens, IST):%H:%M}. Waiting.")
        while clock() < opens and not it.stopping:
            pause(1)
    if it.stopping:
        raise Halt("stopped by you")
    if not opens <= clock() < ends:
        raise Halt("the approval is not open; run renew")
    failures, away, offline, stays = 0, 0, False, True
    it.put_stop()
    it.start_db()
    it.app_service("start")
    while True:
        park(it)
        if it.stopping:
            raise Halt("stopped by you")
        now = clock()
        if now >= ends:
            return say("The approval has ended. Operation stopped; STOP is in place. Run renew.")
        # One check since the last 03:30 always lasts until the next one: the runtime's own limit is 24 hours.
        due = next_maintenance(now)
        if it.scrubbed() < due - DAY:
            it.note("maintenance")
            it.failing = it.scrubbed()          # until it is done; supervise() tells it
            it.maintain()
            it.failing = None
            say("Maintenance done: encrypted backup and journal check.")
            if not it.stopping:
                weekly_check(it, clock())
            if ends - clock() < WARN:
                it.tell(f"The approval ends {when(ends)}. Run renew before then, or the bot stops.")
        if it.stopping:
            raise Halt("stopped by you")
        if clock() >= min(due, ends):       # maintenance itself can pass a deadline
            continue
        online = it.online()
        stays = stays or online                 # False: this bot ended without a connection, so it waits for one
        if not online and not (stays and it.app_on()):
            if not offline:
                it.note("waiting for the internet")
                say("No internet connection. Waiting for it.")
            offline = True
            for _ in range(12):                 # a reminder may be due: its limit is five minutes
                pause(5)
                if it.stopping or it.online():
                    break
            continue
        offline = False
        it.publish()
        it.stop.unlink()
        child, began = it.launch(), clock()
        it.note("running")
        look = began                            # without internet the one try of this start waits for it, as long as this runtime lives
        say(f"Running. Next maintenance {when(due)}. Approval ends {when(ends)}."
            + (" That is soon: run renew." if ends - now < WARN else ""))
        while child.poll() is None and not it.stopping and clock() < min(due, ends):
            if look is not None and clock() >= look:
                online, look = online or it.online(), clock() + 15
                if online:
                    threading.Thread(target=tell_problems, args=(it, now, ends), daemon=True).start()
                    look = None
            pause(1)
        if os.path.lexists(it.stop) and not it.stopping:    # not ours: only the owner or another command lifts it again
            raise OwnStop("STOP was put in place")
        if child.poll() is None or it.stopping or clock() >= min(due, ends):
            continue
        it.put_stop()
        if child.returncode == NO_TELEGRAM:     # nothing is wrong here: wait, however long it takes
            away = 1 if clock() - began >= STABLE else away + 1
            it.note("waiting for Telegram")
            say("The runtime could not reach Telegram.")
            if not it.online():                 # start again as soon as the connection is back
                stays = False
                continue
            again = clock() + AWAY[min(away, len(AWAY)) - 1]
        else:
            it.note("waiting after a failure")
            failures = 1 if clock() - began >= STABLE else failures + 1
            say(f"The runtime stopped by itself (exit {child.returncode}, attempt {failures} of {MAX_FAILURES}).")
            if failures >= MAX_FAILURES:
                raise Halt("the runtime keeps stopping; see operation.log")
            again = clock() + PAUSE
        while clock() < again and not it.stopping:
            pause(1)


def background(it, clock=time.time, pause=time.sleep):
    """operate() for nobody watching. Returns why it ended when the next login may start it again; a Halt may not be retried."""
    outages = 0
    while True:
        if clock() >= it.approval()[1]:
            return ENDED
        it.note("waiting for Docker and the database")
        until = clock() + DOCKER_WAIT
        while not it.ready():
            if it.stopping:
                raise Halt("stopped by you")
            if clock() >= until:
                return "Docker or the database did not start within an hour; the next login tries again, or run enable"
            pause(10)
        began = clock()
        try:
            operate(it, clock, pause)
            return ENDED
        except Halt:
            raise
        except Exception as exc:                # Docker going away looks like this; anything else needs the owner
            it.put_stop()
            say(f"Interrupted: {type(exc).__name__}.")
            again = clock() + PAUSE
            while clock() < again and not it.stopping:
                pause(1)
            if it.stopping:
                raise Halt("stopped by you") from None
            outages = 1 if clock() - began >= STABLE else outages + 1
            if it.db_up() or outages >= MAX_FAILURES:
                raise Halt(f"unexpected {type(exc).__name__}; see operation.log") from None


def tell_stop(it, reason):
    """The one Telegram message for a stop that nobody asked for."""
    if it.failing is not None:
        return it.notify(f"maintenance since {it.failing}", "The nightly maintenance with the backup failed, and the bot has stopped. "
                         "Reminders are not sent until it runs again. On the laptop, status shows the reason.")
    if reason == ENDED:
        return it.notify(f"ended {it.approval()[1]}", "The approval has ended, and the bot has stopped. Reminders are not sent until it "
                         "runs again. Run renew on the laptop.")
    it.notify(f"stop {it.began}", stopped_text(reason))


def stopped_text(reason):
    return (f"The bot has stopped: {reason}. Reminders are not sent until it runs again. On the laptop, look at status, "
            "then run enable.")


def supervise(it, work):
    """Run the operation to its end, whatever ends it: STOP back, runtime gone, reason recorded."""
    def interrupted(*_):         # only a flag, so it can interrupt neither a launch nor putting STOP back
        it.asked = True

    for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, interrupted)
    reason, code, told = None, 1, True
    try:
        reason, code = work(it) or ENDED, 0
    except OwnStop as exc:
        reason, told = str(exc), False
    except Halt as exc:
        reason = str(exc)
    except Exception as exc:     # never print command lines or database output
        reason = f"{type(exc).__name__}; see operation.log"
    finally:
        it.put_stop()
        asked = it.stopping                     # before `halted` below, which also reads as stopping
        if code and asked:
            if it.background and reason == "stopped by you":
                reason = "asked to stop (disable, renew, or a shutdown)"
        elif code and autostart() == "on":      # the next login must not try this again
            set_autostart("halted")
        if it.child is not None:
            try:
                it.child.wait(120)
            except subprocess.TimeoutExpired:
                say("The runtime is still closing.")
        it.note("stopped", reason or "interrupted")
        if not asked:
            it.tell(f"The bot has stopped: {reason or 'interrupted'}. Reminders are not sent until it runs again.")
            if told:
                try:
                    tell_stop(it, reason or "interrupted")
                except Exception as exc:
                    say(f"The stop was not told in Telegram: {type(exc).__name__}.")
        say(f"Stopped: {reason}. STOP is in place.")
    return code


SHORTCUT = "$f = [Environment]::GetFolderPath('Startup') + '\\Dincharya.lnk'; "


def windows(script):
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference='Stop'; " + script],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=True)
    except (OSError, subprocess.SubprocessError):
        raise Halt("Windows did not accept the Startup shortcut") from None


def shortcut(program, distro):
    """PowerShell that makes the per-user Startup shortcut. Same form as the Start menu entries WSL itself makes."""
    target = f'-d {distro} --cd ~ -- {sys.executable} -B {program} run'
    if "'" in target or len(target.split()) != 9:
        raise Halt("a path or the WSL name is missing or contains a space or a quote")
    return (SHORTCUT + "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($f); "
            "$s.TargetPath = $env:ProgramFiles + '\\WSL\\wslg.exe'; if (-not (Test-Path $s.TargetPath)) { throw 'wslg.exe' }; "
            f"$s.Arguments = '{target}'; $s.Description = 'Dincharya background operation'; $s.Save()")


def go_on(lock, wanted=None, wait=90):
    """Switch the background run on, release the caller's lock and start it exactly as a login does. With `wanted`, only while
    that is still the owner's choice: `disable` can come in between."""
    if wanted and autostart() != wanted:
        return False
    program = STATE / "autostart/personal-operate.py"           # a copy: this checkout may change branch or go away
    program.parent.mkdir(mode=0o700, exist_ok=True)
    if Path(__file__).resolve() != program:
        shutil.copyfile(__file__, program.with_suffix(".tmp"))
        os.replace(program.with_suffix(".tmp"), program)
    windows(shortcut(program, os.environ.get("WSL_DISTRO_NAME", "")))
    if wanted and autostart() != wanted:
        return False
    began = time.time()
    set_autostart("on")
    lock.close()                                # from here `disable` wins: the run itself looks again
    windows(SHORTCUT + "Start-Process -FilePath $f")
    while time.time() < began + wait:
        if (read_json("operation-status.json") or {}).get("at", 0) >= began:
            return True
        if autostart() != "on":
            return False
        time.sleep(1)
    raise Halt("Windows did not start the background run; run enable to try again")


def enable(ask=input):
    lock = take_lock()
    if lock is None:
        sys.exit("It is already running. status shows more; disable stops it.")
    it = Installation()
    opens, ends = it.approval()
    if not opens - 900 <= time.time() < ends:
        raise Halt("the approval is not open; run renew")
    if ask(f"The bot will answer you and send your reminders in the background, now and after every Windows login, until you "
           f"run disable or the approval ends ({when(ends)}). Type enable: ").strip() != "enable":
        sys.exit("Not enabled.")
    refuse_unfinished_upgrade()
    it.put_stop()
    try:
        go_on(lock)
    except BaseException:
        lock.close()
        disable()
        raise
    time.sleep(5)
    return status()


def disable():
    set_autostart("off")                        # the background run sees this within a second
    try:
        windows(SHORTCUT + "if (Test-Path $f) { Remove-Item $f }")
    except Halt:
        print("The shortcut Dincharya in the Windows Startup folder could not be removed. It does nothing while this is off.")
    print("Stopping. During maintenance this takes a few minutes.")
    lock = take_lock(900, stopping=True)
    if lock is None:
        sys.exit("The operation has not ended yet. STOP is in place. Run disable again.")
    set_autostart("off")                        # it may have recorded a halt meanwhile
    it = Installation()
    it.app_service("stop")
    if it.db_up():
        park(it)
        print("Off. STOP is in place and no runtime is running.")
    else:
        print("Off. STOP is in place. The database is not running, so nothing was checked there.")
    return 0


def status():
    lock, last, wanted = take_lock(0), read_json("operation-status.json") or {}, autostart()
    if lock is None and last.get("state", "stopped") == "stopped":
        print("Operation: not running; enable, disable or renew is at work.")
    elif lock is None and not os.path.exists(f"/proc/{last.get('pid')}"):
        print("Operation: a runtime is left over without its supervisor. Run disable, then enable.")
    elif lock is None:
        print(f"Operation: {last.get('state', 'running')}, started {when(last.get('began', time.time()))} "
              f"{'in the background' if last.get('background') else 'in a terminal'}.")
    else:
        lock.close()
        print("Operation: not running." + ("" if last.get("state", "stopped") == "stopped" else
                                           " It ended without a normal stop, for example a power loss."))
    print("Background: " + dict(on="on; starts at every Windows login.", off="off.",
                                renewing="on hold: a renewal is running or was not finished. Run renew again, or enable.",
                                halted="off after a problem. Look at the reason below, then run enable.")[wanted])
    if last.get("reason"):
        print(f"Last stop: {when(last['stopped'])}, {last['reason']}.")
    it = Installation()
    ends = it.approval()[1]
    print(f"Last maintenance: {when(it.scrubbed())}. Approval ends {when(ends)}. STOP "
          f"{'present' if os.path.lexists(it.stop) else 'absent'}.")
    checked = read_json("restore-check.json")
    if checked is None:
        print("Weekly restore check: not yet; it follows the next nightly maintenance.")
    elif checked["at"] == checked.get("passed"):
        print(f"Weekly restore check: passed {when(checked['at'])}, {checked['rows']} rows in {checked['tables']} tables.")
    else:
        print(f"WARNING: the weekly restore check failed {when(checked['at'])} ({checked['problem']}). Last passed: "
              + (when(checked["passed"]) if "passed" in checked else "never") + ". It is repeated every night.")
    copied = read_json("backup-copy-status.json") or {}
    if not (STATE / "backup-copy.json").exists():
        print("Backup copy outside the laptop: not set up.")
    elif not copied:
        print("Backup copy outside the laptop: not yet; it follows the next nightly maintenance.")
    elif copied["at"] == copied.get("passed"):
        print(f"Backup copy outside the laptop: made {when(copied['at'])}.")
    else:
        print(f"WARNING: the backup copy outside the laptop failed {when(copied['at'])}. Last made: "
              + (when(copied["passed"]) if "passed" in copied else "never") + ". It is tried again after the next nightly backup.")
    if ends - time.time() < WARN:
        print("WARNING: the approval " + ("has ended" if ends <= time.time() else "ends soon") + ". Run renew.")
    return 0


def run():
    """The background run. Its output goes to operation-background.log in the private state folder."""
    log = os.open(STATE / "operation-background.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    os.dup2(log, 1)
    os.dup2(log, 2)
    lock = take_lock()
    if lock is None:
        say("Not started: another operation, or a runtime it left, holds the lock.")
        return 1
    put_stop(STATE / "operator/STOP")           # after a power loss it can be absent
    if autostart() != "on":
        say(f"Not started: the background run is {autostart()}.")
        lock.close()
        if autostart() == "halted":
            wait_to_tell()
        return 0
    try:
        it = Installation()
    except Exception as exc:
        set_autostart("halted")
        reason = str(exc) if isinstance(exc, Halt) else type(exc).__name__
        write_json("operation-status.json", dict(state="stopped", at=time.time(), reason=reason, stopped=time.time()))
        say(f"Stopped: {reason}.")
        notify(STATE / "operator", f"stop {time.time()}", stopped_text(reason))
        lock.close()
        wait_to_tell()
        return 1
    it.lock, it.background = lock, True
    code = supervise(it, background)
    if not it.asked:                            # a runtime that is still closing keeps the lock through its own copy
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, signal.SIG_DFL)
        lock.close()
        wait_to_tell()
    return code


def renewal(ask=input):
    helper = runpy.run_path(str(Path(__file__).resolve().with_name("with-recovery-key.py")), run_name="operate_unlock")
    resume = autostart() in ("on", "renewing")
    if ask("Renew the approval of this same release for 35 days from today. This stops the bot for some minutes, makes an "
           "encrypted backup, checks that it restores, and records the renewal. Nothing is sent. "
           + ("The background run then goes on by itself. " if resume else "") + "Type renew: ").strip() != "renew":
        sys.exit("Not renewed.")
    if resume:
        set_autostart("renewing")
    os.umask(0o077)
    lock = take_lock(900 if resume else 3, stopping=resume)     # before the configuration is chosen: a renewal replaces it
    if lock is None:
        sys.exit("The operation has not ended yet. Run renew again." if resume else
                 "Operation is running. Stop it with Ctrl+C in its terminal, or run disable, then renew.")
    try:
        renew(Installation(renewing=True), unlock=lambda: helper["unwrap"]().encode())
    except KeyboardInterrupt:
        say("Interrupted. STOP is in place. Run renew again to continue.")
        return 1
    except Exception as exc:                    # the session's own refusals are safe to show; anything else is only named
        known = isinstance(exc, (Halt, ValueError, RuntimeError)) or type(exc).__name__ == "Stop"
        say(f"Stopped: {exc if known else type(exc).__name__}. STOP is in place. Run renew again to continue.")
        return 1
    if not resume:
        print("Run enable or start to continue.")
    elif not go_on(lock, "renewing"):           # halted or disabled meanwhile
        print("The background run stays off. See status.")
    else:
        print("The background run goes on when the new approval opens, ten minutes after the renewal.")
    return 0


def start(ask=input):
    lock = take_lock()
    if lock is None:
        sys.exit("Operation is already running. status shows where; disable stops it.")
    it = Installation()
    it.lock = lock
    show(it)
    if it.approval()[1] - time.time() < WARN:
        print("The approval ends soon. You can run renew first.")
    if ask("The bot will answer you and send your reminders until you press Ctrl+C. Type start: ").strip() != "start":
        sys.exit("Not started.")
    return supervise(it, operate)


def show(it):
    opens, ends = it.approval()
    age = (time.time() - it.scrubbed()) / 3600
    print(f"Release {it.config['revision'][:12]}. Approval {when(opens)} to "
          f"{datetime.fromtimestamp(ends, IST):%d %b %Y %H:%M} IST. Last journal check {age:.1f} h ago. "
          f"STOP {'present' if os.path.lexists(it.stop) else 'ABSENT'}.")


def check():
    it = Installation()
    show(it)
    print("Health:", it.health())
    return 0


COMMANDS = dict(enable=enable, disable=disable, status=status, check=check, start=start, renew=renewal, run=run)


def main(argv):
    if len(argv) != 1 or argv[0] not in COMMANDS:
        sys.exit("usage: personal-operate.py " + " | ".join(COMMANDS))
    try:
        return COMMANDS[argv[0]]()
    except Halt as exc:
        sys.exit(f"Stopped: {exc}.")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
