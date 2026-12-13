"""Real ports for the telegram-e2e executor. NOT EXECUTED under offline engineering.

`run_live` is reached only from `host.py`, which runs from the verified commit export. Order (fail closed):
1. two-factor digest gate and lunar clock;                           -> exit 64 on refusal
2. prerequisite fence: any stack step still owned by another package -> exit 65 (Blocked), BEFORE the grant;
3. run root: owner-only, on tmpfs, holding only the client boundary readback and the verified export;
4. client egress boundary readback for this process's network namespace;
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


def check_root(root, home, *, expected, mountinfo=None, uid=None):
    uid = os.getuid() if uid is None else uid
    root = Path(root)
    refuse(not root.is_absolute() or tgt.path_forbidden(root, home), "run root must be an absolute non-home path")
    info = os.lstat(root)
    refuse(not os.path.isdir(root) or os.path.islink(root) or info.st_uid != uid or info.st_mode & 0o077,
           "run root must be an owner-only directory")
    mountinfo = Path("/proc/self/mountinfo").read_text() if mountinfo is None else mountinfo
    refuse(not on_tmpfs(root, mountinfo), "run root must be on tmpfs (secrets never reach persistent storage)")
    refuse(sorted(os.listdir(root)) != sorted(expected), "run root contents differ from the expected set")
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
        if "pid" in ids:
            arg = arg.replace("{APP_PID}", str(ids["pid"]))
        refuse(e2e.PLACEHOLDER.search(arg.replace("{{", "").replace("}}", "")), "unrendered placeholder in a step")
        out.append(arg)
    return out


class DockerStack:
    def __init__(self, plan, run, root, *, repo, authority, pins, deny, grant, mapping, home, clock=time.time,
                 sleep=time.sleep, monotonic=time.monotonic, pending=None):
        tgt.refuse(set(mapping) != {"{NONCE}", "{ROOT}", "{UID}", "{GID}", "{HOST}", "{CANDIDATE}", "{BOT_ID}",
                                    "{TEST_USER_ID}", "{BOT_API_IPV4}"}
                   or not tgt.NONCE.fullmatch(mapping["{NONCE}"]), "stack rendering values incomplete")
        self.plan, self.run, self.root = environment._sub(plan, mapping), run, Path(root)
        self.repo, self.authority, self.pins, self.deny, self.grant, self.home = repo, authority, pins, deny, grant, home
        self.nonce, self.bot_api = mapping["{NONCE}"], mapping["{BOT_API_IPV4}"]
        self.clock, self.sleep, self.monotonic = clock, sleep, monotonic
        self.pending = PREREQUISITES_OPEN if pending is None else pending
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

    @staticmethod
    def _write_private(path, data):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)

    # -- phases ------------------------------------------------------------------------------------------------------
    def _steps(self, phase):
        for step in self.plan["stack"][phase]:
            sid = step["id"]
            if sid in self.pending:
                raise e2e.Blocked(f"stack step {sid}: {self.pending[sid]}")
            if sid == "start-application":
                os.unlink(self._session("STOP"))  # armed only after every earlier step succeeded
            if "argv" in step:
                self._argv_step(step)
            else:
                self._internal(step)

    def _argv_step(self, step):
        sid, argv = step["id"], render(step["argv"], self.ids)
        stdin = e2e.nft_ruleset([self.bot_api]).encode("ascii") if sid == "app-boundary-apply" else None
        out = self._run(sid, argv, timeout=step.get("timeout_s", 60), stdin=stdin)
        if "expect_stdout" in step:
            refuse(out.strip() != step["expect_stdout"], f"step {sid} observed an unexpected value")
        if sid == "app-boundary-readback":
            try:
                doc = json.loads(out)
            except ValueError:
                raise Refused("application boundary readback is not JSON") from None
            boundary.verify_ruleset(doc, {self.bot_api})
            boundary.pid_netns_inode(self.ids["pid"])
        elif sid == "release-window":
            self.psql(None, stdin=("BEGIN;\n" + out + "\nCOMMIT;\n").encode("utf-8"), sid=sid)
        elif sid == "bot-preflight":
            try:
                report = json.loads(out)
            except ValueError:
                raise Refused("bot preflight report is not JSON") from None
            self.preflight = botapi.evaluate_preflight(report, self.pins, self.deny, self.grant)
        create = step.get("create")
        if create == "pid":
            value = out.strip()
            refuse(not value.isdigit() or int(value) <= 1, "application PID readback invalid")
            self.ids["pid"] = int(value)
        elif create:
            value = out.strip()
            refuse(not value or any(c not in "0123456789abcdef" for c in value), f"step {sid} returned no object id")
            self.created["networks" if create.startswith("network:") else "containers"].append(value)
            self.ids[create] = value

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

    def provision(self):
        self._steps("provision")

    def arm(self):
        self._steps("arm")

    def _argv(self, phase, sid):
        return render(next(s for s in self.plan["stack"][phase] if s["id"] == sid)["argv"], self.ids)

    def stop(self):
        """STOP, wait for exit, postflight, stop the container; secrets unlinked unconditionally (finally)."""
        result = {"application": "not-started", "postflight": "unresolved", "secrets": "unknown"}
        try:
            self._session("STOP").touch()
            if "app" in self.ids:
                result["application"] = "still-running"
                end = self.monotonic() + 30
                while self.monotonic() < end:
                    if "python" not in self._run("wait-application-exit", self._argv("stop", "wait-application-exit"),
                                                 timeout=15):
                        result["application"] = "exited"
                        break
                    self.sleep(1)
                try:
                    out = self._run("bot-postflight", self._argv("stop", "bot-postflight"), timeout=90)
                    result["postflight"] = botapi.evaluate_postflight(json.loads(out), self.pins)["status"]
                except (Refused, ValueError):
                    result["postflight"] = "unresolved"
                self._run("stop-application", self._argv("stop", "stop-application"), timeout=30)
        finally:
            paths = [self._session(n) for n in SECRET_FILES] + [self.root / "pg" / "password"]
            for path in paths:
                try:
                    os.unlink(path)
                except FileNotFoundError:
                    pass
            result["secrets"] = "removed" if not any(os.path.lexists(p) for p in paths) else "residual"
        return result

    def teardown(self):
        """Remove ONLY recorded ids whose run label reads back as this run's nonce; verify the label inventory."""
        removed, status = {"containers": 0, "networks": 0}, "clean"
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
        app, verified, note = self.stack.ids["app"], False, ""
        if kind == "pause-application":
            rc, _ = self.run(["docker", "pause", app], timeout=15)
            verified = rc == 0 and self._inspect("{{.State.Paused}}") == "true"
        elif kind == "disconnect-egress":
            slots = self._slots(context["rule"])
            if not slots or any(s["state"] != "pending" or s["due"] <= self.clock() + 30 for s in slots):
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
                rc, _ = self.run(["docker", "kill", "--signal", "KILL", app], timeout=15)
                verified = (rc == 0 and self._inspect("{{.State.Running}}") == "false"
                            and not any(s["state"] == "sent" for s in self._slots(context["rule"])))
            note = "" if verified else "kill did not land while the slot was leased"
        record = {"case": case_id, "kind": kind, "verified": verified, "note": note}
        self.applied.append(record)
        return record

    def release(self, kind):
        if kind != "pause-application":
            return {"verified": True}
        rc, _ = self.run(["docker", "unpause", self.stack.ids["app"]], timeout=15)
        return {"verified": rc == 0 and self._inspect("{{.State.Paused}}") == "false"}


def run_live(plan, manifest, values, env, *, home, repo, root, runner, clock=time.time, monotonic=time.monotonic,
             mountinfo=None, netns_inode=None):
    """Exact authorized execution path from the verified export `repo`. Returns (exit_code, summary)."""
    now = int(clock())
    digest = env.get(e2e.GATE_ENV, "")
    reason = e2e.gate(env, plan, now, **values)
    if reason:
        return environment.EXIT_REFUSED, {"refused": reason}
    open_items = prerequisites(plan)
    if open_items:
        raise e2e.Blocked("; ".join(open_items))
    root = check_root(root, home, expected={"client-boundary.json", "source"}, mountinfo=mountinfo)
    observed = boundary.own_netns_inode() if netns_inode is None else netns_inode
    client = boundary.verify_readback(read_small(root / "client-boundary.json"), "client",
                                      set(e2e.MTPROTO_DCS.values()), observed)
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
    (root / "session" / "STOP").touch()  # removed only by the reviewed arm phase
    mapping = {"{NONCE}": tgt.Target.new_nonce(), "{ROOT}": str(root), "{UID}": str(os.getuid()),
               "{GID}": str(os.getgid()), "{HOST}": environment.DAEMON_ID, "{CANDIDATE}": values["candidate"],
               "{BOT_ID}": str(pins.bot_id), "{TEST_USER_ID}": str(pins.user_id),
               "{BOT_API_IPV4}": values["bot_api_ipv4"]}
    stack = DockerStack(plan, runner, root, repo=repo, authority=authority, pins=pins, deny=deny, grant=grant,
                        mapping=mapping, home=home)
    oracle = PsqlOracle(stack)
    adapter = userclient.TelethonUserClient(session, mtproto, pins.bot_username, e2e.MTPROTO_DCS)
    bounds = e2e.RUN_BOUNDS
    driver = userclient.Driver(adapter, pins, deny, stop_file=root / "session" / "STOP",
                               run_deadline=monotonic() + (values["window_end"] - int(clock())),
                               retrieval=logic.RetrievalPlan(**bounds["retrieval"]),
                               await_plan=userclient.AwaitPlan(**bounds["await"]), quiet_s=bounds["quiet_s"],
                               reply_window_s=bounds["reply_window_s"], run_messages=bounds["messages"],
                               run_callbacks=bounds["callbacks"], rpc_timeout_s=bounds["rpc_timeout_s"])
    ports = e2e.Ports(stack, driver, oracle, DockerFaults(runner, stack, oracle), token=RUNTIME_TOKEN)
    summary = e2e.Executor(manifest, ports, pins, tag="L2" + secrets.token_hex(3)).run(values["run"])
    summary["boundary"] = {"client": client["destinations"], "app": [values["bot_api_ipv4"]]}
    summary["preflight"] = stack.preflight
    return (0 if summary["run_verdict"] == "COMPLETE" else 1), summary
