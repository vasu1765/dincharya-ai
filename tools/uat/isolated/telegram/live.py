"""Real ports for the telegram-e2e executor. NOT EXECUTED under offline engineering.

`run_live` is reached only from `host.py`, which runs from the verified commit export. Order (fail closed):
1. two-factor digest gate and lunar clock;                           -> exit 64 on refusal
2. prerequisite fence: any stack step still owned by another package -> exit 65 (Blocked), BEFORE the grant;
3. run root: owner-only, on tmpfs (verified on the OPENED directory with fstatfs), holding only the verified export;
4. installed privileged helper verified, then a FRESH challenge-bound client egress readback of this process's own
   network namespace (never a saved file);
5. single-use owner grant consumed atomically (never restored, also after an uncertain attempt);
6. only then: deny pins, MTProto credentials, Telethon session (all open-time validated), Docker, Bot API.
Runner contract: `runner(argv, *, timeout, stdin=None) -> (returncode, stdout)`; a non-zero code refuses.
"""
import json
import os
from pathlib import Path
import secrets
import time

from .. import environment
from .. import target as tgt
from . import boundary, botapi, credentials, e2e, logic, receipts, userclient

RUNTIME_TOKEN = object()   # held only by run_live; e2e.provenance requires this exact object for live evidence
LABEL_KEY = "org.dincharya.uat-telegram"
# Stack steps whose native implementation belongs to another package: the run is fenced (exit 65) before the grant.
PREREQUISITES_OPEN = {
    "lunar-fixture": "publication of the pinned lunar-functional fixture pack into the telegram stack",
    "start-relay": "dedicated synthetic relay container install (laptop_beta.sh pattern) for the telegram label",
    "synthetic-authority": "package A adopted planned-cutover authority path for the test user and bot",
    "custody": "package A custody root and digest (daily_launcher.provision --custody-root/--custody-sha256)",
}
SECRET_FILES = ("bot.key", "personal_gateway.key", "personal_worker.key", "relay.key")


class Refused(tgt.TargetRefused):
    """A live-path precondition or step result is not the approved one."""


def refuse(condition, message):
    if condition:
        raise Refused(message)


def prerequisites(plan, pending=None):
    """Open prerequisites for this plan; non-empty means the run must stop Blocked before any grant/credential use."""
    pending = PREREQUISITES_OPEN if pending is None else pending
    steps = [s["id"] for phase in plan["stack"].values() for s in phase]
    found = [f"{sid}: {pending[sid]}" for sid in steps if sid in pending]
    return found + [f"{k}: {v}" for k, v in sorted((plan.get("blockers") or {}).items())]


def on_tmpfs(path, mountinfo):
    """True when the longest mount point containing `path` is a tmpfs (from /proc/self/mountinfo text)."""
    path, best, kind = str(Path(path)), "", None
    for line in mountinfo.splitlines():
        left, sep, right = line.partition(" - ")
        fields = left.split()
        if not sep or len(fields) < 5 or not right.split():
            continue
        point = fields[4].replace("\\040", " ")
        if (path == point or path.startswith(point.rstrip("/") + "/")) and len(point) >= len(best):
            best, kind = point, right.split()[0]
    return kind == "tmpfs"


TMPFS_MAGIC = 0x01021994


def _fs_type(fd):
    """Filesystem magic of an OPEN descriptor (fstatfs); None when the platform offers no way to read it."""
    import ctypes
    import ctypes.util

    libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
    buf = ctypes.create_string_buffer(120)
    if libc.fstatfs(fd, buf) != 0:
        return None
    return int.from_bytes(buf.raw[:8], "little")


def check_root(root, home, *, expected, mountinfo=None, uid=None, fstype=None):
    """The run root is checked through ONE opened directory descriptor: it must be a real directory (no symlink),
    owner-only, owned by this user, and its filesystem (fstatfs of the open fd) must be tmpfs. The lexical mountinfo
    comparison is kept as a second, independent check."""
    uid = os.getuid() if uid is None else uid
    root = Path(root)
    refuse(not root.is_absolute() or tgt.path_forbidden(root, home), "run root must be an absolute non-home path")
    try:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        raise Refused("run root cannot be opened as a directory") from None
    try:
        info = os.fstat(fd)
        refuse(info.st_uid != uid or info.st_mode & 0o077, "run root must be an owner-only directory")
        magic = (_fs_type if fstype is None else fstype)(fd)
        refuse(magic != TMPFS_MAGIC, "the opened run root is not on tmpfs (secrets never reach persistent storage)")
        listing = sorted(os.listdir(fd))
    finally:
        os.close(fd)
    mountinfo = Path("/proc/self/mountinfo").read_text() if mountinfo is None else mountinfo
    refuse(not on_tmpfs(root, mountinfo), "run root must be on tmpfs (mountinfo)")
    refuse(listing != sorted(expected), "run root contents differ from the expected set")
    return root


def read_small(path, limit=65536):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        refuse((info.st_mode & 0o170000) != 0o100000 or info.st_size > limit, f"{Path(path).name}: not a bounded file")
        return os.read(fd, limit + 1)
    finally:
        os.close(fd)


def render(argv, ids):
    """Fill runtime ids; any remaining template placeholder refuses. Docker's `{{...}}` format strings are not
    placeholders and pass unchanged."""
    out = []
    for arg in argv:
        if arg == "{DRAIN_START}":
            if ids.get("drain_start"):
                out.append("--drain-start")
            continue
        if "app" in ids:
            arg = arg.replace("{APP_CID}", ids["app"])
        if "post" in ids:
            arg = arg.replace("{POST_CID}", ids["post"])
        if "pid" in ids:
            arg = arg.replace("{APP_PID}", str(ids["pid"]))
        if "challenge" in ids:
            arg = arg.replace("{CHALLENGE}", ids["challenge"])
        refuse(e2e.PLACEHOLDER.search(arg.replace("{{", "").replace("}}", "")), "unrendered placeholder in a step")
        out.append(arg)
    return out


def check_helper(plan, repo, *, lstat=os.lstat, opener=os.open, owner_uid=0):
    """The installed privileged helper must be a root-owned regular file that nobody else can write, in a root-owned
    directory nobody else can write, byte-identical to the pinned source of the verified export."""
    spec = plan["privileged_helper"]
    path = Path(spec["installed_path"])
    source = Path(repo, spec["source"]).read_bytes()
    refuse(environment.sha256(source) != spec["sha256"], "helper source differs from the plan pin")
    for node, kind in ((path, "file"), (path.parent, "directory")):
        info = lstat(node)
        refuse(info.st_uid != owner_uid or info.st_mode & 0o022, f"installed helper {kind} is not root-owned/unwritable")
        refuse(kind == "file" and ((info.st_mode & 0o170000) != 0o100000 or not info.st_mode & 0o111 or info.st_nlink != 1),
               "installed helper is not a single regular executable file")
    fd = opener(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        refuse(info.st_uid != owner_uid or info.st_mode & 0o022 or info.st_size > 65536, "installed helper changed")
        installed = os.read(fd, 65537)
    finally:
        os.close(fd)
    refuse(environment.sha256(installed) != spec["sha256"], "installed helper bytes differ from the pinned source")
    return spec["sha256"]


class DockerStack:
    def __init__(self, plan, run, root, *, repo, authority, pins, deny, grant, mapping, home, clock=time.time,
                 sleep=time.sleep, monotonic=time.monotonic, pending=None, record=None, source_guard=None, fstype=None):
        tgt.refuse(set(mapping) != {"{NONCE}", "{ROOT}", "{UID}", "{GID}", "{HOST}", "{CANDIDATE}", "{BOT_ID}",
                                    "{TEST_USER_ID}", "{BOT_API_IPV4}"}
                   or not tgt.NONCE.fullmatch(mapping["{NONCE}"]), "stack rendering values incomplete")
        self.plan, self.run, self.root = environment._sub(plan, mapping), run, Path(root)
        self.repo, self.authority, self.pins, self.deny, self.grant, self.home = repo, authority, pins, deny, grant, home
        self.nonce, self.bot_api = mapping["{NONCE}"], mapping["{BOT_API_IPV4}"]
        self.clock, self.sleep, self.monotonic = clock, sleep, monotonic
        self.pending = PREREQUISITES_OPEN if pending is None else pending
        self.record, self.postflight = record, "unresolved"
        self.fstype = _fs_type if fstype is None else fstype
        self.source_guard, self.ns = source_guard, {}      # export fingerprint recheck; first-readback namespace pins
        self.hold = self.root / "HOLD"                    # startup fence: HOST-only, never mounted, never the operator STOP
        try:
            self.root_fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
            info = os.fstat(self.root_fd)
            self.root_identity = (info.st_dev, info.st_ino)
        except OSError:
            self.root_fd, self.root_identity = None, None
        self.ids = {"drain_start": bool(grant.get("drain_start"))}
        self.created = {"containers": [], "networks": []}
        self.names = {"egress": f"dincharya-uat-telegram-{self.nonce}-egress"}
        self.preflight = None

    # -- runner contract ---------------------------------------------------------------------------------------------
    def _run(self, sid, argv, *, timeout=60, stdin=None):
        rc, out = self.run(argv, timeout=timeout, stdin=stdin)
        refuse(rc != 0, f"step {sid} failed (exit {rc})")
        return out.decode("utf-8", "strict") if isinstance(out, bytes) else out

    def psql(self, sql, stdin=None, sid="psql"):
        argv = ["docker", "exec", "-i", self.ids["pg"], "psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1",
                "-U", "postgres", "-d", tgt.DB_NAME] + (["-c", sql] if sql else ["-f", "-"])
        return self._run(sid, argv, timeout=120, stdin=stdin).strip()

    def rendered(self):
        """Every argv step of every phase as rendered for this run (runtime ids still {APP_CID}/{APP_PID})."""
        return [(phase, s["id"], s["argv"]) for phase in ("provision", "arm", "stop", "teardown")
                for s in self.plan["stack"][phase] if "argv" in s]

    def _session(self, name):
        return self.root / "session" / name

    def _verify_root(self):
        """Later writes stay bound to the VERIFIED root identity: the descriptor opened at check time must still be the
        directory the path names (a replaced path or a re-mounted root is refused) and still be tmpfs."""
        if self.root_fd is None:
            return
        try:
            now = os.stat(self.root, follow_symlinks=False)
        except OSError:
            raise Refused("run root vanished") from None
        refuse((now.st_dev, now.st_ino) != self.root_identity, "run root is no longer the verified directory")
        refuse(self.fstype(self.root_fd) != TMPFS_MAGIC, "run root is no longer tmpfs")

    def _write_private(self, path, data):
        self._verify_root()
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
        try:
            rel = os.fspath(Path(path).relative_to(self.root))
        except ValueError:
            rel = None
        if self.root_fd is not None and rel is not None:
            fd = os.open(rel, flags, 0o600, dir_fd=self.root_fd)   # fd-relative: bound to the verified directory
        else:
            fd = os.open(path, flags, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)

    # -- phases ------------------------------------------------------------------------------------------------------
    def _steps(self, phase):
        for step in self.plan["stack"][phase]:
            self._do(step)

    def _do(self, step):
        sid = step["id"]
        if sid in self.pending:
            raise e2e.Blocked(f"stack step {sid}: {self.pending[sid]}")
        if sid == "start-application":
            self._verify_root()
            os.unlink(self.hold)  # armed only after every earlier step succeeded (the host-only HOLD, never STOP)
        if "argv" in step:
            self._argv_step(step)
        else:
            self._internal(step)

    def _save(self, phase="run", status="open"):
        if self.record is not None:
            self.record.save(self.created, phase, status)

    def _expected_destinations(self, role):
        bot = [(self.bot_api, boundary.APP_PORTS["bot_api"])]
        if role == "post":
            return set(bot)
        return set(bot) | {(self.ids["ip:pg"], boundary.APP_PORTS["db"]), (self.ids["ip:relay"], boundary.APP_PORTS["relay"])}

    def _verify_boundary(self, role, out):
        pid = self.ids["pid" if role == "app" else "post_pid"]
        result = boundary.verify_fresh_readback(
            out, role=role, allowed=self._expected_destinations(role), challenge=self.ids["challenge"],
            now=self.clock(), own_inode=boundary.own_netns_inode(), netns=self.ns.get(role),
            expect={"container": self.ids["app" if role == "app" else "post"], "nonce": self.nonce, "pid": pid})
        self.ns.setdefault(role, result["netns_inode"])     # every later readback must name THIS namespace
        return result

    def reverify_app(self):
        """Fresh attachment and boundary readback of the application (after a reconnect, before it may deliver)."""
        self._step("provision", "app-attached-check")
        self._step("provision", "app-boundary-readback")

    def _argv_step(self, step):
        sid = step["id"]
        if step.get("create") and self.source_guard is not None:
            self.source_guard()    # the exported tree about to be mounted is still the authenticated one
        if any("{CHALLENGE}" in a for a in step["argv"]):
            self.ids["challenge"] = secrets.token_hex(16)   # a fresh challenge per privileged call
        argv = render(step["argv"], self.ids)
        out = self._run(sid, argv, timeout=step.get("timeout_s", 60))
        if "expect_stdout" in step:
            refuse(out.strip() != step["expect_stdout"], f"step {sid} observed an unexpected value")
        if sid in ("app-boundary-apply", "app-boundary-readback"):
            self._verify_boundary("app", out)
        elif sid in ("post-boundary-apply", "post-boundary-readback"):
            self._verify_boundary("post", out)
        elif sid in ("app-attached-check", "post-attached-check"):
            try:
                networks = set(json.loads(out))
            except (ValueError, TypeError):
                raise Refused("network readback is not JSON") from None
            prefix = f"dincharya-uat-telegram-{self.nonce}"
            want = ({f"{prefix}-private", f"{prefix}-egress"} if sid.startswith("app") else {"none", f"{prefix}-egress"})
            refuse(networks != want, "container is not on exactly its run networks")
        elif sid == "release-window":
            self.psql(None, stdin=("BEGIN;\n" + out + "\nCOMMIT;\n").encode("utf-8"), sid=sid)
        elif sid == "bot-preflight":
            try:
                report = json.loads(out)
            except ValueError:
                raise Refused("bot preflight report is not JSON") from None
            self.preflight = botapi.evaluate_preflight(report, self.pins, self.deny, self.grant)
        elif sid == "bot-postflight":
            try:
                self.postflight = botapi.evaluate_postflight(json.loads(out), self.pins)["status"]
            except ValueError:
                raise Refused("bot postflight report is not JSON") from None
        capture = step.get("capture")
        if capture:
            self.ids[capture] = boundary.approved_private(out.strip())
        create = step.get("create")
        if create in ("pid", "post-pid"):
            value = out.strip()
            refuse(not value.isdigit() or int(value) <= 1, "process PID readback invalid")
            self.ids["pid" if create == "pid" else "post_pid"] = int(value)
        elif create:
            value = out.strip()
            refuse(not value or any(c not in "0123456789abcdef" for c in value), f"step {sid} returned no object id")
            self.created["networks" if create.startswith("network:") else "containers"].append(value)
            self.ids[create] = value
            self._save()   # the owner recovery record is current BEFORE the next step can fail

    def _internal(self, step):
        sid = step["id"]
        if sid in ("inventory-before", "inventory-after"):
            refuse(self.inventory(step["label"]), f"{sid}: labelled resources present")
        elif sid == "pg-key":
            (self.root / "pg").mkdir(mode=0o700)
            self._write_private(self.root / "pg" / "password", secrets.token_hex(32).encode("ascii"))
        elif sid == "wait-ready":
            self.wait_ready(step["timeout_s"])
        elif sid == "remove-pg-key":
            os.unlink(self.root / "pg" / "password")
        elif sid == "identity-check":
            parts = self.psql(step["sql"], sid=sid).split("|")
            refuse(len(parts) != 7 or parts[0] != tgt.DB_NAME or parts[3] != "true" or parts[4] != "0",
                   "fresh cluster identity differs")
            self.ids["system_identifier"] = parts[1]
        elif step.get("internal") == "migrate":
            raw = Path(self.repo, step["stdin_file"]).read_bytes()
            refuse(environment.sha256(raw) != step["stdin_sha256"], "migration bytes differ from the pin")
            self.psql(None, stdin=raw, sid=sid)
        elif sid == "route-check":
            try:
                routes = json.loads(self.psql(step["sql"], sid=sid))
            except ValueError:
                raise Refused("route readback is not JSON") from None
            refuse(routes != {"conflict_router": True, "gregorian": True}, "application routes are not all installed")
        elif sid == "role-keys":
            self.role_keys(step["roles"])
        elif sid == "approval-file":
            self.approval_file()
        elif sid == "inject-bot-key":
            self.inject_token()
        elif sid == "helper-check":
            check_helper(self.plan, self.repo)
        elif sid == "post-key":
            self.post_key()
        else:
            raise e2e.Blocked(f"stack step {sid}: not implemented")

    def inventory(self, label):
        found = []
        for kind in ("container", "network"):
            argv = ["docker", kind, "ls", *(["-a"] if kind == "container" else []), "--filter", f"label={label}", "-q"]
            found += self._run(f"inventory-{kind}", argv, timeout=15).split()
        return found

    def wait_ready(self, timeout_s):
        end = self.monotonic() + timeout_s
        while True:
            try:
                if self.psql("SELECT 1", sid="wait-ready") == "1":
                    return
            except Refused:
                pass
            refuse(self.monotonic() >= end, "PostgreSQL not ready in time")
            self.sleep(1)

    def role_keys(self, roles):
        for role in roles:
            refuse(role not in ("personal_gateway", "personal_worker"), "unreviewed role")
            key = secrets.token_hex(32)
            self._write_private(self._session(f"{role}.key"), key.encode("ascii"))
            quoted = "'" + key + "'"  # 64 hex characters only: no quoting hazard
            self.psql(None, stdin=f"ALTER ROLE {role} LOGIN PASSWORD {quoted};\n".encode("ascii"), sid="role-keys")

    def approval_file(self):
        host, start, end = environment.DAEMON_ID, self.authority.window_start, self.authority.window_end
        raw = botapi.approval_bytes(self.pins, self.authority.candidate, host, start, end)
        path = self._session("approval.json")
        self._write_private(path, raw)
        botapi.verify_approval(read_small(path), self.pins, self.authority.candidate, host, start, end)
        rows = receipts.parse_snapshot(self.psql(receipts.SNAPSHOT_SQL, sid="authority-readback"))["authority"]
        refuse(rows != [{"recipient": self.pins.user_id, "bot": self.pins.bot_id, "enabled": True}],
               "beta.authority does not name exactly the granted recipient and bot")

    def inject_token(self):
        token = credentials.read_bot_token(self.authority, self.pins, self.deny, home=self.home, repo=self.repo,
                                           now=int(self.clock()))
        self._write_private(self._session("bot.key"), token.value.reveal().encode("ascii"))

    def post_key(self):
        """Copy ONLY the bot key for the separately confined postflight container (exclusive create, 0600)."""
        source = self._session("bot.key")
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            refuse((os.fstat(fd).st_mode & 0o170000) != 0o100000 or os.fstat(fd).st_size > 256, "bot.key is not a bounded file")
            data = os.read(fd, 257)
        finally:
            os.close(fd)
        refuse(not {"post", "post_pid"} <= set(self.ids) or "post" not in self.ns,
               "post key is exposed only after the post container's boundary was verified")
        self._write_private(self.root / "post" / "bot.key", data)

    def provision(self):
        self._steps("provision")

    def arm(self):
        self._steps("arm")

    def _argv(self, phase, sid):
        return render(next(s for s in self.plan["stack"][phase] if s["id"] == sid)["argv"], self.ids)

    def _step(self, phase, sid):
        self._do(next(s for s in self.plan["stack"][phase] if s["id"] == sid))

    def check_daemon(self):
        rc, out = self.run(["docker", "info", "--format", "{{.ID}}"], timeout=15)
        text = out.decode() if isinstance(out, bytes) else out
        return rc == 0 and text.strip() == environment.DAEMON_ID

    POSTFLIGHT_STEPS = ("post-start", "post-pid", "post-boundary-apply", "connect-post-egress", "post-attached-check",
                        "post-boundary-readback", "post-key", "bot-postflight", "stop-post")

    def app_running(self):
        """Verified state of the application container: True / False, or None when it cannot be read back."""
        rc, out = self.run(["docker", "inspect", "--format", "{{.State.Running}}", self.ids["app"]], timeout=15)
        text = (out.decode() if isinstance(out, bytes) else out).strip()
        return None if rc != 0 or text not in ("true", "false") else text == "true"

    def stop(self):
        """STOP, wait for the application to exit and stop it, then run the postflight in a SEPARATELY confined
        container (egress bridge only, helper-verified boundary, bot.key only) that needs neither the stopped
        application nor its worker. Secrets are unlinked unconditionally (finally)."""
        result = {"application": "not-started", "postflight": "unresolved", "secrets": "unknown"}
        try:
            self._session("STOP").touch()
            self._save("stop")
            if "app" in self.ids:
                running = self.app_running()
                result["application"] = "still-running" if running is not False else "exited"
                if running is not False:
                    end = self.monotonic() + 30
                    while running is not False and self.monotonic() < end:
                        if "python" not in self._run("wait-application-exit", self._argv("stop", "wait-application-exit"),
                                                     timeout=15):
                            result["application"] = "exited"
                            break
                        self.sleep(1)
                    self._run("stop-application", self._argv("stop", "stop-application"), timeout=30)
                    if result["application"] == "still-running":
                        result["application"] = "stopped"
                # a killed/exited application never blocks the independent postflight below
            try:
                refuse(not self.check_daemon(), "docker daemon is not the pinned daemon")
                (self.root / "post").mkdir(mode=0o700, exist_ok=True)
                for sid in self.POSTFLIGHT_STEPS:
                    self._step("stop", sid)
                result["postflight"] = self.postflight
            except (Refused, ValueError, OSError, tgt.TargetRefused):
                result["postflight"] = "unresolved"
        finally:
            paths = [self._session(n) for n in SECRET_FILES] + [self.root / "pg" / "password", self.root / "post" / "bot.key"]
            for path in paths:
                try:
                    os.unlink(path)
                except FileNotFoundError:
                    pass
            result["secrets"] = "removed" if not any(os.path.lexists(p) for p in paths) else "residual"
        return result

    def teardown(self):
        """Remove ONLY recorded ids whose run label reads back as this run's nonce, and only on the pinned daemon;
        verify the label inventory; keep the owner recovery record current (`clean` only when nothing remains)."""
        removed, status = {"containers": 0, "networks": 0}, "clean"
        if not self.check_daemon():
            self._save("teardown", "residual")
            return {"containers_removed": 0, "networks_removed": 0, "status": "daemon-mismatch"}
        for kind, inspect, remove, fmt in (
                ("containers", ["docker", "container", "inspect"], ["docker", "rm", "-fv"],
                 "{{index .Config.Labels \"" + LABEL_KEY + "\"}}"),
                ("networks", ["docker", "network", "inspect"], ["docker", "network", "rm"],
                 "{{index .Labels \"" + LABEL_KEY + "\"}}")):
            for oid in reversed(self.created[kind]):
                rc, out = self.run([*inspect, "--format", fmt, oid], timeout=15)
                text = out.decode() if isinstance(out, bytes) else out
                if rc != 0:
                    status = "missing-object"
                elif text.strip() != self.nonce:
                    status = "label-mismatch"
                elif self.run([*remove, oid], timeout=30)[0] == 0:
                    removed[kind] += 1
                else:
                    status = "remove-failed"
        label = next(s for s in self.plan["stack"]["teardown"] if s["id"] == "inventory-after")["label"]
        if status == "clean" and self.inventory(label):
            status = "residual"
        self._save("teardown", "clean" if status == "clean" else "residual")
        return {"containers_removed": removed["containers"], "networks_removed": removed["networks"], "status": status}


class PsqlOracle:
    """Independent read-only SQL through `docker exec psql` as the postgres superuser of the disposable cluster."""

    def __init__(self, stack):
        self.stack = stack

    def snapshot(self):
        refuse(not receipts.SNAPSHOT_SQL.startswith("SELECT "), "oracle statements are read-only")
        return receipts.parse_snapshot(self.stack.psql(receipts.SNAPSHOT_SQL, sid="oracle"))


class DockerFaults:
    """Reviewed infrastructure faults on the run's own application container only; each effect is read back."""

    def __init__(self, run, stack, oracle, *, clock=time.time, sleep=time.sleep, monotonic=time.monotonic):
        self.run, self.stack, self.oracle = run, stack, oracle
        self.clock, self.sleep, self.monotonic = clock, sleep, monotonic
        self.applied = []

    def _inspect(self, fmt):
        rc, out = self.run(["docker", "inspect", "--format", fmt, self.stack.ids["app"]], timeout=15)
        return (out.decode() if isinstance(out, bytes) else out).strip() if rc == 0 else None

    def _slots(self, rule):
        return receipts.rule_slots(receipts.parse_snapshot(self.oracle.snapshot()), rule)

    def apply(self, kind, case_id, context):
        refuse(kind not in e2e.FAULTS, "unreviewed fault")
        app, verified, note, lease = self.stack.ids["app"], False, "", None
        try:
            if kind == "pause-application":
                rc, _ = self.run(["docker", "pause", app], timeout=15)
                verified = rc == 0 and self._inspect("{{.State.Paused}}") == "true"
            elif kind == "disconnect-egress":
                lease = receipts.lease_of(receipts.parse_snapshot(self.oracle.snapshot()), context["rule"], "pending")
                slot = self._slots(context["rule"])[0]
                if slot["due"] <= self.clock() + 30:
                    note = "the slot is not pending at least 30 s before its due time"
                else:
                    rc, _ = self.run(["docker", "network", "disconnect", self.stack.names["egress"], app], timeout=15)
                    nets = self._inspect("{{json .NetworkSettings.Networks}}")
                    verified = rc == 0 and nets is not None and self.stack.names["egress"] not in json.loads(nets)
            else:  # kill-application exactly while the captured rule's slot is leased ('sending')
                end, leased = self.monotonic() + 600, False
                while not leased and self.monotonic() < end:
                    leased = any(s["state"] == "sending" for s in self._slots(context["rule"]))
                    if not leased:
                        self.sleep(0.2)
                if leased:
                    lease = receipts.lease_of(receipts.parse_snapshot(self.oracle.snapshot()), context["rule"], "sending")
                    rc, _ = self.run(["docker", "kill", "--signal", "KILL", app], timeout=15)
                    verified = (rc == 0 and self._inspect("{{.State.Running}}") == "false"
                                and not any(s["state"] == "sent" for s in self._slots(context["rule"])))
                note = "" if verified else "kill did not land while the slot was leased"
        except receipts.Inconclusive as exc:
            verified, note = False, str(exc)[:120]
        record = {"case": case_id, "kind": kind, "verified": verified, "note": note, "lease": lease}
        self.applied.append(record)
        return record

    def release(self, kind):
        if kind != "pause-application":
            return {"verified": True}
        rc, _ = self.run(["docker", "unpause", self.stack.ids["app"]], timeout=15)
        return {"verified": rc == 0 and self._inspect("{{.State.Paused}}") == "false"}

    def recover(self, kind, fault):
        """Presend: restore the application's egress network (its namespace and boundary were never touched). Unknown
        outcome: a restart needs a freshly confined namespace and an owner-reviewed worker reconciliation, which is NOT
        implemented here; it is reported unverified so the case is INCONCLUSIVE-FAULT, never a pass."""
        if kind == "disconnect-egress":
            app = self.stack.ids["app"]
            paused, _ = self.run(["docker", "pause", app], timeout=15)     # nothing can deliver while it is revalidated
            if paused != 0:
                return {"verified": False, "reason": "could not pause for revalidation"}
            try:
                rc, _ = self.run(["docker", "network", "connect", self.stack.names["egress"], app], timeout=15)
                nets = self._inspect("{{json .NetworkSettings.Networks}}")
                ok = rc == 0 and nets is not None and self.stack.names["egress"] in json.loads(nets)
                if ok:
                    self.stack.reverify_app()    # attachment AND the policy in the SAME namespace, before delivery
            except (Refused, tgt.TargetRefused, ValueError):
                ok = False
            if not ok:
                return {"verified": False, "reason": "revalidation failed; the application stays paused"}
            unpaused, _ = self.run(["docker", "unpause", app], timeout=15)
            return {"verified": unpaused == 0}
        return {"verified": False, "reason": "owner-gated recovery (re-confined restart) is a not-executed plan step"}


def run_live(plan, manifest, values, env, *, home, repo, root, runner, clock=time.time, monotonic=time.monotonic,
             mountinfo=None, netns_inode=None, fstype=None, source_guard=None):
    """Exact authorized execution path from the verified export `repo`. Returns (exit_code, summary)."""
    now = int(clock())
    digest = env.get(e2e.GATE_ENV, "")
    reason = e2e.gate(env, plan, now, **values)
    if reason:
        return environment.EXIT_REFUSED, {"refused": reason}
    open_items = prerequisites(plan)
    if open_items:
        raise e2e.Blocked("; ".join(open_items))
    root = check_root(root, home, expected={"source"}, mountinfo=mountinfo, fstype=fstype)
    check_helper(plan, repo)
    observed = boundary.own_netns_inode() if netns_inode is None else netns_inode
    challenge = secrets.token_hex(16)
    nonce = tgt.Target.new_nonce()
    rc, out = runner(["sudo", "-n", e2e.HELPER_PATH, "readback", "client", nonce, challenge], timeout=30)
    refuse(rc != 0, "client boundary readback failed")
    client = boundary.verify_fresh_readback(out, role="client", allowed=set(e2e.MTPROTO_DCS.values()), challenge=challenge,
                                            now=clock(), own_inode=observed)
    record = credentials.RecoveryRecord(home, digest, values["run"], values["candidate"], nonce)   # before the grant
    record.initialize()      # exclusive: an existing record of this digest is never replaced
    grant = credentials.consume_grant(home, digest, values["run"], now, repo=repo)
    authority = e2e.authority(values, digest)
    deny = credentials.load_deny(home, repo=repo)
    pins = credentials.Pins(manifest["bot_username"], values["bot_id"], values["user_id"])
    pins.validate(deny)
    refuse(grant["drain_start"] != values.get("drain_start", False), "grant drain decision differs from the binding")
    mtproto = credentials.read_mtproto(authority, home=home, repo=repo, now=int(clock()))
    session = credentials.read_session(authority, home=home, repo=repo, now=int(clock()))
    credentials.install_log_redaction(mtproto.api_hash)
    (root / "session").mkdir(mode=0o700)
    (root / "HOLD").touch()   # host-only startup fence; the operator's emergency STOP is session/STOP and is NOT pre-created
    mapping = {"{NONCE}": nonce, "{ROOT}": str(root), "{UID}": str(os.getuid()),
               "{GID}": str(os.getgid()), "{HOST}": environment.DAEMON_ID, "{CANDIDATE}": values["candidate"],
               "{BOT_ID}": str(pins.bot_id), "{TEST_USER_ID}": str(pins.user_id),
               "{BOT_API_IPV4}": values["bot_api_ipv4"]}
    stack = DockerStack(plan, runner, root, repo=repo, authority=authority, pins=pins, deny=deny, grant=grant,
                        mapping=mapping, home=home, record=record, source_guard=source_guard, fstype=fstype)
    oracle = PsqlOracle(stack)
    adapter = userclient.TelethonUserClient(session, mtproto, pins.bot_username, e2e.MTPROTO_DCS)
    bounds = e2e.RUN_BOUNDS
    driver = userclient.Driver(adapter, pins, deny, stop_file=root / "session" / "STOP",
                               run_deadline=monotonic() + (values["window_end"] - int(clock())),
                               retrieval=logic.RetrievalPlan(**bounds["retrieval"]),
                               await_plan=userclient.AwaitPlan(**bounds["await"]), quiet_s=bounds["quiet_s"],
                               reply_window_s=bounds["reply_window_s"], run_messages=bounds["messages"],
                               run_callbacks=bounds["callbacks"], rpc_timeout_s=bounds["rpc_timeout_s"],
                               window_start=values["window_start"])
    ports = e2e.Ports(stack, driver, oracle, DockerFaults(runner, stack, oracle), token=RUNTIME_TOKEN)
    binding = {"run": values["run"], "candidate": values["candidate"], "manifest_sha256": plan["manifest"]["sha256"],
               "approval_digest": digest}
    summary = e2e.Executor(manifest, ports, pins, tag="L2" + secrets.token_hex(3), binding=binding,
                           expected_dates=(plan.get("lunar_fixture") or {}).get("expected_first_dates")).run(values["run"])
    summary["boundary"] = {"client": client["destinations"], "app": [values["bot_api_ipv4"], "own pg:5432", "own relay:5678"]}
    summary["preflight"] = stack.preflight
    return (0 if summary["run_verdict"] == "COMPLETE" else 1), summary
