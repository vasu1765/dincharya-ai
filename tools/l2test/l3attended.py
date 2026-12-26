"""Level 3 attended mode: the owner's laptop deployment, fully scripted, executed only under the exact plan digest.

`plan` renders what will be done (target, commands, checks, owner actions) without executing anything. `run` refuses
unless the owner passes the SHA-256 of exactly that plan file (argument or DINCHARYA_L3_APPROVE), inside its window,
from the same clean revision, Docker daemon and unchanged configuration. Progress is kept in the private evidence
directory so the run resumes after the owner's real reboot (detected through the kernel boot id).
See docs/engineering/L3-OPERATIONAL-ACCEPTANCE.md."""
from datetime import datetime, timedelta
import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import signal
import stat
import subprocess
import sys
import time

from . import l3

REPO = l3.REPO
SCOPE = "dincharya L3 attended operational acceptance"
APPROVAL_ENV = "DINCHARYA_L3_APPROVE"
MAX_WINDOW = 6 * 3600
HEX40, HEX64 = re.compile(r"[0-9a-f]{40}"), re.compile(r"[0-9a-f]{64}")
CONFIG_FIELDS = {"revision", "env_file", "custody_sha256", "operator_root", "db_container", "recipient_pem",
                 "recipient_sha256", "recovery_key", "recovery_key_sha256", "evidence", "probe_title"}
PATH_FIELDS = ("env_file", "operator_root", "recipient_pem", "recovery_key", "evidence")


class Refused(Exception):
    """The attended run must not start (or continue): missing or mismatched approval, window, source or target."""


def refuse(condition, reason):
    if condition:
        raise Refused(reason)


def host_command(revision, env_file, custody):
    return ["bash", "scripts/daily-host.sh", revision, env_file, "daily", custody]


def health_command(db):
    return f"docker exec -i {db} bash -s < scripts/daily-health.sh"


# id, FINAL-01 rows, actor, action, checks. Rendered verbatim into the plan the owner approves.
def steps(config):
    db, root = config["db_container"], config["operator_root"]
    start = " ".join(host_command(config["revision"], config["env_file"], config["custody_sha256"]))
    return [
        dict(id="A0-PREFLIGHT", rows=[], actor="runner",
             action=f"Read only: git HEAD and clean tree; sha256sum -c docs/daily-release.sha256; /dev/shm is tmpfs; "
                    f"pinned personal database container {db} (image and compose labels) with no application container; "
                    f"STOP present in {root}; {health_command(db)}.",
             checks=["revision and manifest exact", "last full journal scrub stays under 24 hours old for this whole window", "parked: STOP present, poller and worker false",
                     "host command uses the approved database and STOP directory"]),
        dict(id="A1-BACKUP-RESTORE", rows=["OPS-04"], actor="runner+owner",
             action="Owner enters the CMS recovery-key passphrase (hidden prompt, never stored). Read-only capture as "
                    "personal_backup (inventory and cutover baseline), the unchanged scripts/daily-backup.sh --spool into "
                    "<evidence>/backup/spool, capture again, then the release verify_restore into a networkless tmpfs "
                    "scratch that is removed afterwards.",
             checks=["capture unchanged across the backup", "restored rows, sequences and baseline history equal",
                     "restore scratch removed"]),
        dict(id="A2-PERSISTENCE-BASELINE", rows=["OPS-05"], actor="runner",
             action="Read-only inventory as personal_backup: beta catalog digest, chain markers, every table's row count "
                    "and digest, sequence positions. Hashes only are written to <evidence>.",
             checks=["inventory recorded"]),
        dict(id="A3-REBOOT", rows=["OPS-05"], actor="owner",
             action="Owner reboots the laptop and runs the same `run` command again. The runner pauses (exit 3) until "
                    "the kernel boot id differs from the one recorded here.",
             checks=["boot id changed"]),
        dict(id="A4-POST-REBOOT", rows=["OPS-05"], actor="runner",
             action=f"docker start {db} (no-op when it came back by itself), wait for it; read the same inventory; "
                    f"{health_command(db)}.",
             checks=["same container and data volume", "inventory equal to A2", "no ownership survived the reboot",
                     "STOP still present"]),
        dict(id="A5-START", rows=["OPS-01"], actor="owner+runner",
             action=f"Owner removes {root}/STOP. The runner starts `{start}` in the background (log in <evidence>) and "
                    f"polls {health_command(db)}.",
             checks=["the daily approval is open and 20 minutes remain in it and in this plan's window",
                     "a detached guard recreates STOP when this plan's window ends", "enabled, poller and worker true within 180 s",
                     "uncertain = 0"]),
        dict(id="A6-DUPLICATE-WORKER", rows=["OPS-02"], actor="runner",
             action=f"Starts a second `{start}` while the first runs.",
             checks=["second reaches the sanitized release refusal and exits 1 within 180 s", "first still running", "poller and worker still true"]),
        dict(id="A7-DELIVERY-MISSED", rows=["REM-08", "OPS-01", "OPS-05"], actor="owner+runner",
             action=f"Owner sends the printed `Schedule {config['probe_title']} <tag> on <date> at <time>; 6 minutes "
                    f"before and at start` (start about 12 minutes ahead) and confirms. The runner creates STOP before the "
                    f"first reminder is due, waits past it (health must report it overdue), waits until 40 s after the "
                    f"start, then the owner removes STOP and the runner restarts the host command.",
             checks=["slots end as [cancelled, sent]", "journal 'sent' outcome bound to the delivered message",
                     "owner confirms exactly one Telegram reminder"]),
        dict(id="A8-CLOSE", rows=[], actor="runner",
             action=f"Creates {root}/STOP, waits for the host command to exit, {health_command(db)}, scoped Docker "
                    f"inventory (no L3 or restore scratch container), final report in <evidence>.",
             checks=["poller and worker false", "no scratch left"]),
    ]


# -- configuration and plan ----------------------------------------------------------------------------------------
def private_file_bytes(path, limit=65536):
    path = Path(path)
    info = path.lstat()
    refuse(not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > limit,
           f"{path} must be an owner-only regular file")
    return path.read_bytes()


def load_config(path):
    raw = private_file_bytes(path)
    config = json.loads(raw)
    refuse(set(config) != CONFIG_FIELDS, f"configuration fields must be exactly {sorted(CONFIG_FIELDS)}")
    refuse(not HEX40.fullmatch(config["revision"]), "revision must be a full commit id")
    for key in ("custody_sha256", "db_container", "recipient_sha256", "recovery_key_sha256"):
        refuse(not HEX64.fullmatch(config[key]), f"{key} must be 64 lowercase hex characters")
    for key in PATH_FIELDS:
        refuse(not Path(config[key]).is_absolute(), f"{key} must be an absolute path")
    refuse(not re.fullmatch(r"[A-Za-z][A-Za-z0-9 ]{2,30}", config["probe_title"]), "probe_title: 3-31 letters/digits")
    return config, sha256(raw).hexdigest()


def probe_source():
    head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(REPO), "--no-optional-locks", "status", "--porcelain"],
                           capture_output=True, text=True, check=True).stdout.strip()
    host = subprocess.run(["docker", "info", "--format", "{{.ID}}"], capture_output=True, text=True).stdout.strip()
    return dict(head=head, clean=not dirty, host=host)


def render(config_path, hours=4.0, now=None, probe=None):
    """The canonical plan bytes. Read only: the configuration, git HEAD and the Docker daemon id."""
    config, config_sha = load_config(config_path)
    probe = probe or probe_source()
    refuse(probe["head"] != config["revision"] or not probe["clean"], "render from the exact clean configured revision")
    refuse(not probe["host"], "Docker daemon id unavailable")
    opens = int(now if now is not None else time.time())
    expires = opens + int(hours * 3600)
    refuse(not 0 < expires - opens <= MAX_WINDOW, f"window must be at most {MAX_WINDOW // 3600} hours")
    plan = dict(version=1, scope=SCOPE, revision=config["revision"], host=probe["host"], opens=opens, expires=expires,
                config_path=str(Path(config_path).resolve()), config_sha256=config_sha, config=config,
                steps=steps(config))
    return l3.canonical(plan)


def verify(plan_path, approval, now=None, probe=None):
    """The approved plan, or Refused. Nothing runs before this returns."""
    refuse(not approval, f"owner approval required: pass --approve <plan SHA-256> or set {APPROVAL_ENV}")
    raw = private_file_bytes(plan_path, 1 << 20)
    digest = sha256(raw).hexdigest()
    refuse(approval != digest, "approval does not match the SHA-256 of this exact plan file")
    plan = json.loads(raw)
    refuse(l3.canonical(plan) != raw or plan.get("scope") != SCOPE or plan.get("version") != 1, "not a canonical L3 plan")
    t = now if now is not None else time.time()
    refuse(type(plan["opens"]) is not int or type(plan["expires"]) is not int
           or not 0 < plan["expires"] - plan["opens"] <= MAX_WINDOW
           or not plan["opens"] <= t < plan["expires"], "outside the approved window")
    config, config_sha = load_config(plan["config_path"])
    refuse(config_sha != plan["config_sha256"] or config != plan["config"], "configuration changed after approval")
    refuse(config["revision"] != plan["revision"], "host command revision differs from the plan")
    refuse(plan["steps"] != steps(config), "plan steps differ from this revision's procedure")
    probe = probe or probe_source()
    refuse(probe["head"] != plan["revision"] or not probe["clean"], "checkout differs from the approved clean revision")
    refuse(probe["host"] != plan["host"], "Docker daemon differs from the approved host")
    return plan, digest


# -- execution -----------------------------------------------------------------------------------------------------
def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


class Context:
    """Everything a step touches. Tests replace `ask`, `sleep`, `boot` and the step table."""

    def __init__(self, plan, digest, ask=input, out=print):
        self.plan, self.digest, self.config = plan, digest, plan["config"]
        self.ask, self.out = ask, out
        self.sleep, self.boot = l3.wall_sleep, boot_id
        self.evidence = Path(self.config["evidence"])
        if self.evidence.exists():
            refuse(self.evidence.is_symlink() or not self.evidence.is_dir()
                   or self.evidence.stat().st_uid != os.getuid() or self.evidence.stat().st_mode & 0o077,
                   "evidence must be a private directory")
            refuse(any(self.evidence.iterdir()) and not (self.evidence / "progress.json").exists(),
                   "a fresh plan needs an empty private evidence directory")
        else:
            self.evidence.mkdir(mode=0o700)
        self.progress_path = self.evidence / "progress.json"
        self.child = self.guard = None
        self.stop_required = False
        self._rehearse = None

    @property
    def R(self):
        if self._rehearse is None:
            self._rehearse = l3.rehearse_module()
        return self._rehearse

    # progress -----------------------------------------------------------------------------------------------
    def load(self):
        if self.progress_path.exists():
            progress = json.loads(private_file_bytes(self.progress_path, 1 << 22))
            refuse(progress.get("plan_sha256") != self.digest, "evidence directory belongs to a different plan")
            return progress
        return dict(plan_sha256=self.digest, done=[], results={})

    def save(self, progress):
        tmp = self.progress_path.with_name("progress.json.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as handle:
            json.dump(progress, handle, indent=1, sort_keys=True, default=str)
        os.replace(tmp, self.progress_path)

    # target helpers -----------------------------------------------------------------------------------------
    @property
    def stop_file(self):
        return Path(self.config["operator_root"]) / "STOP"

    def health(self):
        return l3.health(self.config["db_container"], REPO / "scripts" / "daily-health.sh")

    def reader(self):
        return self.R["reader"](self.config["db_container"], "personal_backup")

    def state(self):
        live = self.reader()
        columns, fingerprints, sequences = self.R["inventory"](live)
        markers = live("SELECT " + " AND ".join(f"{m} IS NOT NULL" for m in l3.CHAIN_MARKERS) + ";")
        refuse(markers != "t", "required migration chain objects missing")
        return dict(catalog=dict(functions=live(l3.CATALOG), chain_markers=True),
                    columns=columns, fingerprints=fingerprints, sequences=sequences)

    def confirm(self, prompt, expected):
        answer = self.ask(f"{prompt} [type '{expected}']: ").strip().lower()
        if answer != expected:
            raise RuntimeError("owner did not confirm")

    def start_host(self, name):
        log = open(self.evidence / name, "wb")
        os.chmod(self.evidence / name, 0o600)
        proc = subprocess.Popen(host_command(self.config["revision"], self.config["env_file"], self.config["custody_sha256"]),
                                cwd=REPO, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                start_new_session=True)
        log.close()
        return proc

    def wait_health(self, predicate, timeout, what):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            try:
                last = self.health()
                if predicate(last):
                    return last
            except RuntimeError:
                pass
            self.sleep(3)
        raise RuntimeError(f"{what} not reached within {timeout} s (last health {last})")

    def create_stop(self):
        if not os.path.lexists(self.stop_file):
            fd = os.open(self.stop_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(fd)


GUARD = ("import os,sys,time\n"
         "path,end=sys.argv[1],float(sys.argv[2])\n"
         "while time.time()<end: time.sleep(0.25)\n"
         "try: os.close(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600))\n"
         "except FileExistsError: pass\n")


def start_guard(ctx):
    """A detached process that recreates STOP when the approved window ends. It outlives a killed driver."""
    if ctx.guard is None:
        ctx.guard = subprocess.Popen([sys.executable, "-I", "-c", GUARD, str(ctx.stop_file), str(ctx.plan["expires"])],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
    refuse(ctx.guard.poll() is not None, "the window guard is not running")


def check_target(ctx):
    """Compare the actual daily-host target before relying on the configured STOP path."""
    compose = ["docker", "compose", "--env-file", ctx.config["env_file"], "-f", "ops/daily-compose.yaml",
               "-f", "ops/daily-custody.yaml", "--profile", "personal"]
    resolved = subprocess.run(compose + ["config", "--format", "json"], cwd=REPO, capture_output=True,
                              check=True, timeout=60)
    mounts = json.loads(resolved.stdout)["services"]["operator"]["volumes"]
    roots = [v["source"] for v in mounts if v["target"] == "/run/daily" and v["type"] == "bind"]
    refuse(roots != [ctx.config["operator_root"]], "STOP directory differs from the operator mount")
    db = subprocess.run(compose + ["ps", "-aq", "db"], cwd=REPO, capture_output=True, text=True,
                        check=True, timeout=60).stdout.strip()
    refuse(db != ctx.config["db_container"], "Compose database differs from the approved container")
    return {v["target"]: v["source"] for v in mounts}


def check_scrub(ctx, mounts):
    """The runtime refuses a journal whose last full scrub is over 24 hours old. Find out before the reboot, not at A5."""
    scrubbed = json.loads(private_file_bytes(Path(mounts["/run/daily-journal"]) / "segments.json", 1 << 22))["scrubbed_ns"]
    refuse(ctx.plan["expires"] * 10**9 > scrubbed + 24 * 3600 * 10**9,
           "the journal scrub expires inside this window; scrub again, then render a new plan")


def check_window(ctx, remaining=0):
    """A delayed owner response must never release STOP outside the attended scope."""
    from dincharya.daily_live import Approval
    from dincharya.planned_cutover import APPROVAL_SECONDS
    refuse(not ctx.plan["opens"] <= time.time() < ctx.plan["expires"], "outside the approved window")
    raw = private_file_bytes(ctx.stop_file.parent / "approval.json")
    opens = json.loads(raw)["start"]
    refuse(type(opens) is int and time.time() < opens,
           f"the daily approval opens at {datetime.fromtimestamp(opens, l3.IST):%H:%M} IST; run the same command after that")
    auth = Approval.read(raw, ctx.plan["revision"], ctx.plan["host"])
    refuse(auth.profile != "daily" or auth.end - auth.start not in APPROVAL_SECONDS, "a daily approval of 7 or 35 days is required")
    # A daily approval outlasts this window. start_guard() parks the
    # runtime at the end of the window even if this driver is killed.
    refuse(min(auth.end, ctx.plan["expires"]) <= time.time() + remaining, "insufficient attended time remaining")


def a0_preflight(ctx):
    refuse(not os.path.lexists(ctx.stop_file), "STOP must be present before the attended run")
    check_scrub(ctx, check_target(ctx))
    ctx.R["parked_container"](ctx.config["db_container"])
    subprocess.run(["sha256sum", "--quiet", "-c", "docs/daily-release.sha256"], cwd=REPO, check=True,
                   capture_output=True, timeout=120)
    refuse(subprocess.run(["findmnt", "-n", "-M", "/dev/shm", "-o", "FSTYPE"], capture_output=True,
                          text=True).stdout.strip() != "tmpfs", "/dev/shm must be tmpfs")
    h = ctx.health()
    refuse(h["poller"] or h["worker"], f"the personal runtime is running: {h}")
    return dict(health=h)


def a1_backup_restore(ctx):
    cfg = ctx.config
    cert, key = Path(cfg["recipient_pem"]), Path(cfg["recovery_key"])
    refuse(sha256(cert.read_bytes()).hexdigest() != cfg["recipient_sha256"], "recipient certificate pin mismatch")
    refuse(sha256(key.read_bytes()).hexdigest() != cfg["recovery_key_sha256"], "recovery key pin mismatch")
    passphrase = getpass.getpass("CMS recovery key passphrase: ").encode()

    def backup(container, spool, certificate, pin):
        return ctx.R["backup"](REPO, container, spool, certificate, pin)

    before = l3.scoped_inventory()["restore_scratches"]
    result = l3.backup_and_verify(cfg["db_container"], ctx.evidence / "backup", cfg["operator_root"], backup,
                                  cfg["revision"], (cert, key, passphrase), rehearse=ctx.R)
    refuse(l3.scoped_inventory()["restore_scratches"] != before, "restore scratch left behind")
    return {k: result[k] for k in ("archive_sha256", "tables", "rows", "inventory_equal", "history_equal")}


def a2_baseline(ctx):
    state = ctx.state()
    container = json.loads(subprocess.run(["docker", "inspect", ctx.config["db_container"]], capture_output=True,
                                          check=True, text=True).stdout)[0]
    mounts = sorted((m.get("Type"), m.get("Name") or m.get("Source"), m.get("Destination")) for m in container["Mounts"])
    return dict(state=state, mounts=mounts, boot_id=ctx.boot(), summary=l3.summarize(state))


def a3_reboot(ctx, progress):
    recorded = progress["results"]["A2-PERSISTENCE-BASELINE"]["boot_id"]
    if ctx.boot() == recorded:
        return None
    return dict(boot_id_before=recorded, boot_id_after=ctx.boot())


def a4_post_reboot(ctx, progress):
    check_target(ctx)
    refuse(not os.path.lexists(ctx.stop_file), "STOP must be present after reboot")
    db = ctx.config["db_container"]
    baseline = progress["results"]["A2-PERSISTENCE-BASELINE"]
    running = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", db], capture_output=True,
                             text=True).stdout.strip() == "true"
    if not running:
        subprocess.run(["docker", "start", db], check=True, capture_output=True, timeout=120)
    deadline = time.monotonic() + 120
    while subprocess.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", db], capture_output=True,
                         text=True).stdout.strip() != "healthy":
        if time.monotonic() > deadline:
            raise RuntimeError("database container not healthy after the reboot")
        ctx.sleep(2)
    after = a2_baseline(ctx)
    if [list(m) for m in after["mounts"]] != [list(m) for m in baseline["mounts"]]:
        raise RuntimeError("database mounts changed across the reboot")
    if after["state"] != baseline["state"]:
        raise RuntimeError("database inventory changed across the reboot: " + json.dumps(
            {k: after["state"][k] != baseline["state"][k] for k in after["state"]}))
    h = ctx.health()
    if h["poller"] or h["worker"] or not os.path.lexists(ctx.stop_file):
        raise RuntimeError(f"unexpected state after reboot: {h}, STOP present {os.path.lexists(ctx.stop_file)}")
    return dict(auto_started=running, inventory_equal=True, summary=after["summary"])


def a5_start(ctx):
    refuse(not os.path.lexists(ctx.stop_file), "STOP must still be present before A5")
    check_target(ctx)
    health = ctx.health()
    refuse(health["poller"] or health["worker"] or health["uncertain"],
           "inspect outstanding ownership or uncertain deliveries before removing STOP")
    check_window(ctx, 20 * 60)
    start_guard(ctx)
    ctx.stop_required = True  # The owner can remove STOP before answering the prompt.
    ctx.confirm(f"Remove {ctx.stop_file} now to start the personal runtime", "removed")
    refuse(os.path.lexists(ctx.stop_file), "STOP is still present")
    check_window(ctx, 20 * 60)
    ctx.child = ctx.start_host("host-1.log")
    h = ctx.wait_health(lambda h: h["enabled"] and h["poller"] and h["worker"], 180, "runtime ownership")
    if ctx.child.poll() is not None or h["uncertain"]:
        raise RuntimeError(f"runtime not healthy: exit {ctx.child.poll()}, {h}")
    return dict(health=h)


def a6_duplicate(ctx):
    if ctx.child is None or ctx.child.poll() is not None:
        raise RuntimeError("the first runtime is not running (resume after A5 is not supported; restart from A5)")
    dup = ctx.start_host("host-duplicate.log")
    try:
        code = dup.wait(180)
    except subprocess.TimeoutExpired:
        os.killpg(dup.pid, 15)
        raise RuntimeError("the duplicate runtime was not refused within 180 s")
    h = ctx.health()
    # Compose can also exit nonzero before reaching the release. The daily
    # launcher sanitizes the journal writer lock exception to "Exception".
    log = (ctx.evidence / "host-duplicate.log").read_bytes().splitlines()
    refuse(code != 1 or b"Daily release stopped: Exception" not in log,
           "second command did not reach the expected release refusal")
    if ctx.child.poll() is not None or not (h["poller"] and h["worker"]):
        raise RuntimeError(f"duplicate exit {code}, first exit {ctx.child.poll()}, health {h}")
    return dict(duplicate_exit=code, release_refusal=True, health=h)


def a7_delivery_missed(ctx):
    check_window(ctx, 17 * 60)
    live = ctx.reader()
    t = secrets.token_hex(3)
    now = datetime.now(l3.IST)
    start = (now + timedelta(minutes=13)).replace(second=0, microsecond=0)
    early = start - timedelta(minutes=6)
    title = f"{' '.join(ctx.config['probe_title'].split())} {t}"
    ctx.out(f"\nIn Telegram send exactly:\n  Schedule {title} on {start:%Y-%m-%d} at {start:%H:%M}; "
            f"6 minutes before and at start\nand press Confirm.")
    ctx.confirm("When the bot has confirmed the rule", "confirmed")
    rows = live("SELECT s.state||'|'||extract(epoch FROM s.due)::bigint FROM beta.slot s JOIN beta.occurrence o "
                f"ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule WHERE p.state='active' AND p.title='{title}' "
                "ORDER BY s.due").splitlines()
    if rows != [f"pending|{int(early.timestamp())}", f"pending|{int(start.timestamp())}"]:
        raise RuntimeError(f"probe slots not as expected: {rows}")
    if (early - datetime.now(l3.IST)).total_seconds() < 60:
        raise RuntimeError("too little time left before the first reminder; rerun A7 with a fresh plan")
    ctx.create_stop()
    try:
        ctx.child.wait(90)
    except subprocess.TimeoutExpired:
        raise RuntimeError("runtime did not stop on STOP") from None
    ctx.sleep(max(0, (early - datetime.now(l3.IST)).total_seconds() + 25))
    report = ctx.health()
    if report["worker"] or report["pending"] < 1 or report["oldest_due_seconds"] < 20:
        raise RuntimeError(f"health does not report the overdue reminder: {report}")
    ctx.sleep(max(0, (start - datetime.now(l3.IST)).total_seconds() + 40))
    check_target(ctx)
    refuse(not os.path.lexists(ctx.stop_file), "STOP was removed before the restart prompt")
    check_window(ctx)
    refuse((datetime.now(l3.IST) - start).total_seconds() > 120,
           "missed reminder restart is too late for the five-minute delivery window")
    ctx.confirm(f"Remove {ctx.stop_file} now to restart the runtime", "removed")
    refuse(os.path.lexists(ctx.stop_file), "STOP is still present")
    check_window(ctx)
    refuse((datetime.now(l3.IST) - start).total_seconds() > 120,
           "missed reminder restart is too late for the five-minute delivery window")
    ctx.child = ctx.start_host("host-2.log")
    health = ctx.wait_health(lambda h: h["poller"] and h["worker"], 180, "runtime ownership after restart")
    refuse(ctx.child.poll() is not None or health["uncertain"], "restarted runtime requires inspection")
    deadline = time.monotonic() + 120
    while True:
        states = live("SELECT s.state||'|'||s.attempts||'|'||coalesce(s.chat::text,'')||'|'||coalesce(s.message::text,'') "
                      "FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule "
                      f"WHERE p.title='{title}' ORDER BY s.due").splitlines()
        if [s.split("|")[0] for s in states] == ["cancelled", "sent"] or time.monotonic() > deadline:
            break
        ctx.sleep(3)
    if [s.split("|")[:2] for s in states] != [["cancelled", "0"], ["sent", "1"]]:
        raise RuntimeError(f"probe slots after restart: {[s.split('|')[:2] for s in states]}")
    _, _, chat, message = states[1].split("|")
    outcome = live("SELECT count(*) FROM beta.journal_delivery_outcome j "
                   "JOIN beta.journal_delivery_reservation r USING(operation) "
                   "JOIN beta.proposal p ON p.id=r.rule "
                   f"WHERE p.title='{title}' AND extract(epoch FROM r.starts)={int(start.timestamp())} "
                   "AND r.minutes=0 AND r.attempt=1 AND j.outcome='sent' "
                   f"AND j.chat={int(chat)} AND j.message={int(message)}")
    if outcome != "1":
        raise RuntimeError("no journal 'sent' outcome for the delivered probe")
    refuse(ctx.child.poll() is not None, "runtime exited during the probe")
    ctx.create_stop()
    ctx.confirm(f"Did Telegram show exactly ONE '{title}' reminder (none for '6 minutes before')?", "yes")
    return dict(probe=t, report_while_down={k: report[k] for k in ("worker", "pending", "oldest_due_seconds")},
                slots=["cancelled", "sent"], journal_sent=1, owner_confirmed_single_delivery=True)


def a8_close(ctx):
    ctx.create_stop()
    if ctx.child is not None:
        try:
            ctx.child.wait(90)
        except subprocess.TimeoutExpired:
            raise RuntimeError("runtime did not stop on STOP")
    h = ctx.wait_health(lambda h: not h["poller"] and not h["worker"], 60, "parked runtime")
    inventory = l3.scoped_inventory()
    if any(inventory.values()):
        raise RuntimeError(f"scoped Docker resources remain: {inventory}")
    return dict(health=h, scoped_inventory=inventory)


ORDER = ["A0-PREFLIGHT", "A1-BACKUP-RESTORE", "A2-PERSISTENCE-BASELINE", "A3-REBOOT", "A4-POST-REBOOT", "A5-START",
         "A6-DUPLICATE-WORKER", "A7-DELIVERY-MISSED", "A8-CLOSE"]
TABLE = {"A0-PREFLIGHT": a0_preflight, "A1-BACKUP-RESTORE": a1_backup_restore, "A2-PERSISTENCE-BASELINE": a2_baseline,
         "A3-REBOOT": a3_reboot, "A4-POST-REBOOT": a4_post_reboot, "A5-START": a5_start,
         "A6-DUPLICATE-WORKER": a6_duplicate, "A7-DELIVERY-MISSED": a7_delivery_missed, "A8-CLOSE": a8_close}
WITH_PROGRESS = ("A3-REBOOT", "A4-POST-REBOOT")
# Steps after A5 need the runtime child of this same invocation; a resumed invocation restarts at A5.
SAME_INVOCATION = ("A6-DUPLICATE-WORKER", "A7-DELIVERY-MISSED", "A8-CLOSE")


def execute(ctx, table=None):
    # A detached daily-host child can outlive its driver. Park even if an owner
    # interrupts a prompt, a progress write fails or the command is terminated.
    try:
        return _execute(ctx, table)
    finally:
        if ctx.stop_required or ctx.child is not None:
            ctx.create_stop()
        if ctx.guard is not None:   # STOP is back, so the guard has nothing left to do
            ctx.guard.terminate()
            ctx.guard.wait(10)


def _execute(ctx, table=None):
    """Run the remaining steps in order. Exit 0 complete; 1 a step failed (STOP is recreated); 3 paused for the reboot."""
    table = table or TABLE
    progress = ctx.load()
    refuse("A8-CLOSE" in progress["done"], "attended plan already completed")
    if progress.get("probe_started"):
        ctx.create_stop()
        raise Refused("probe already started; inspect the result before requesting a new plan")
    if "A5-START" in progress["done"]:
        # Park an interrupted host before checking ownership at A5 again.
        ctx.create_stop()
        progress["done"] = [s for s in progress["done"] if s not in SAME_INVOCATION and s != "A5-START"]
    for step in ORDER:
        if step in progress["done"]:
            continue
        ctx.out(f"-- {step}", flush=True)
        try:
            refuse(not ctx.plan["opens"] <= time.time() < ctx.plan["expires"], "outside the approved window")
            if step == "A7-DELIVERY-MISSED":
                # Do not ask for a second probe after an interruption.
                progress["probe_started"] = True
                ctx.save(progress)
            result = table[step](ctx, progress) if step in WITH_PROGRESS else table[step](ctx)
        except Exception as exc:
            if step != "A0-PREFLIGHT":
                ctx.create_stop()
            # Do not copy composed environment values, user replies or SQL rows to the report.
            reason = str(exc) if isinstance(exc, Refused) else type(exc).__name__
            progress["results"][step] = dict(status="FAIL", detail=reason)
            ctx.save(progress)
            ctx.out(f"FAIL  {step}: {reason}\nCheck STOP and private evidence in {ctx.evidence}", flush=True)
            return 1
        if result is None:   # A3: the owner has not rebooted yet
            ctx.save(progress)
            ctx.out("PAUSED: reboot the laptop now, then run the same command again to resume at A4.", flush=True)
            return 3
        progress["results"][step] = dict(result, status="PASS")
        progress["done"].append(step)
        ctx.save(progress)
        ctx.out(f"PASS  {step}", flush=True)
    summary = {s: {k: v for k, v in progress["results"][s].items() if k not in ("state",)} for s in ORDER}
    report = ctx.evidence / "l3-attended-report.json"
    report.write_text(json.dumps(dict(plan_sha256=ctx.digest, revision=ctx.plan["revision"], steps=summary),
                                 indent=1, default=str) + "\n")
    os.chmod(report, 0o600)
    ctx.out(f"L3 attended acceptance complete: {report}", flush=True)
    return 0


def write_template(target):
    """Prepare a private worksheet from Git alone, without contacting the laptop deployment."""
    revision = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True).strip()
    fields = {name: "" for name in sorted(CONFIG_FIELDS)}
    fields.update(revision=revision, probe_title="L3 probe")
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(fields, handle, indent=2)
        handle.write("\n")
    return 0


def main_plan(config, out_path, hours=4.0, out=print):
    raw = render(config, hours)
    target = Path(out_path)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(raw)
    plan = json.loads(raw)
    out(json.dumps(plan, indent=1))
    out(f"\nPlan written to {target} (not executed). Owner approval digest:\n{sha256(raw).hexdigest()}")
    out(f"Run it with: python -B scripts/l3test.py attended run --plan {target} --approve <digest>")
    return 0


def main_run(plan_path, approval, out=print):
    try:
        plan, digest = verify(plan_path, approval or os.environ.get(APPROVAL_ENV))
    except Refused as exc:
        out(f"REFUSED (not run): {exc}", flush=True)
        return 3
    signals = (signal.SIGHUP, signal.SIGTERM, signal.SIGINT)

    def interrupted(*_):
        # A second hangup must not interrupt the STOP write during unwinding.
        for sig in signals:
            signal.signal(sig, signal.SIG_IGN)
        raise KeyboardInterrupt

    previous = {sig: signal.signal(sig, interrupted) for sig in signals}
    try:
        return execute(Context(plan, digest, out=out))
    except (KeyboardInterrupt, Refused) as exc:
        out(f"Stopped: {exc or 'interrupted'}. Check STOP before continuing.", flush=True)
        return 1
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


if __name__ == "__main__":
    sys.exit("use scripts/l3test.py")
