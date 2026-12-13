"""Real ports for the telegram-e2e executor. NOT EXECUTED under offline engineering.

Every class here performs network or Docker side effects only when its methods are called by `run_live`, which first
requires the two-factor digest gate, the open window and every stat-only credential check. Steps whose exact native
implementation still depends on another package are refused with `e2e.Blocked` naming the step, never simulated.
"""
import json
import os
from pathlib import Path
import secrets
import time

from .. import environment
from .. import target as tgt
from . import botapi, credentials, e2e, logic, userclient

# Internal stack steps whose native implementation is not part of this package (exact blocker text in the handoff).
NATIVE_PENDING = {
    "start-relay": "dedicated synthetic relay container install (laptop_beta.sh pattern) for the telegram label",
    "synthetic-authority": "package A adopted planned-cutover authority path for the test user and bot",
}


class DockerStack:
    live = True

    def __init__(self, plan, run, root, *, home, repo, authority, pins, deny, poster, mapping):
        tgt.refuse(set(mapping) != {"{NONCE}", "{ROOT}", "{UID}", "{GID}", "{HOST}", "{CANDIDATE}"}
                   or not tgt.NONCE.fullmatch(mapping["{NONCE}"]), "stack rendering values incomplete")
        self.plan, self.run, self.root = environment._sub(plan, mapping), run, root
        self.home, self.repo, self.authority, self.pins, self.deny, self.poster = home, repo, authority, pins, deny, poster
        self.ids = {}

    def _steps(self, phase):
        for step in self.plan["stack"][phase]:
            if step["id"] == "start-application":
                os.unlink(Path(self.root, "session", "STOP"))  # armed only after every earlier step succeeded
            if "argv" in step:
                argv = [a.replace("{APP_CID}", self.ids.get("app", "{APP_CID}")) for a in step["argv"]]
                if any("{" in a for a in argv):
                    raise e2e.Blocked(f"step {step['id']} has an unrendered placeholder")
                stdin = f"POSTGRES_PASSWORD={secrets.token_hex(32)}\n".encode() if step["id"] == "start-postgres" else None
                out = self.run(argv, timeout=step.get("timeout_s", 60), stdin=stdin)
                if "expect_stdout" in step and out.strip() != step["expect_stdout"]:
                    raise tgt.TargetRefused(f"step {step['id']} observed an unexpected value")
                if "create" in step:
                    self.ids[step["create"]] = out.strip()
            elif step["id"] == "inject-bot-key":
                self.inject_token()
            elif step["id"] == "bot-preflight":
                self.preflight = botapi.preflight(self._api(), self.pins, self.deny)
            elif step["id"] in ("inventory-before", "inventory-after"):
                tgt.refuse(self.inventory(step["label"]), f"{step['id']}: labelled resources present")
            elif step["id"] == "wait-ready":
                self.wait_ready(step["timeout_s"])
            elif step["id"] == "identity-check":
                parts = self.psql(step["sql"]).split("|")
                tgt.refuse(not parts or parts[0] != tgt.DB_NAME, "fresh cluster identity differs")
                self.ids["system_identifier"] = parts[1] if len(parts) > 1 else None
            elif step["id"] == "role-keys":
                self.role_keys(step["roles"])
            elif step["internal"] == "migrate":
                raw = Path(self.repo, step["stdin_file"]).read_bytes()
                tgt.refuse(environment.sha256(raw) != step["stdin_sha256"], "migration bytes differ from the pin")
                self.run([a.replace(environment.CID_T, self.ids["pg"]) for a in environment.psql("-f", "-")],
                         timeout=120, stdin=raw)
            else:
                raise e2e.Blocked(f"stack step {step['id']}: {NATIVE_PENDING.get(step['id'], 'not implemented')}")

    def psql(self, sql, stdin=None):
        argv = ["docker", "exec", "-i", self.ids["pg"], "psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1",
                "-U", "postgres", "-d", tgt.DB_NAME] + (["-c", sql] if sql else ["-f", "-"])
        return self.run(argv, timeout=30, stdin=stdin).strip()

    def inventory(self, label):
        return [line for kind in ("container", "network") for line in
                self.run(["docker", kind, "ls", *(["-a"] if kind == "container" else []), "--filter", f"label={label}", "-q"],
                         timeout=15).split()]

    def wait_ready(self, timeout_s):
        end = time.monotonic() + timeout_s
        while True:
            try:
                if self.psql("SELECT 1") == "1":
                    return
            except Exception:
                pass
            tgt.refuse(time.monotonic() >= end, "PostgreSQL not ready in time")
            time.sleep(1)

    def role_keys(self, roles):
        session = Path(self.root, "session")
        for role in roles:
            tgt.refuse(role not in ("personal_gateway", "personal_worker"), "unreviewed role")
            key = secrets.token_hex(32)
            fd = os.open(session / f"{role}.key", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as handle:
                handle.write(key)
            literal = "'" + key + "'"  # 64 hex characters only: no quoting hazard
            self.psql(None, stdin=f"ALTER ROLE {role} LOGIN PASSWORD {literal};\n".encode())

    def _api(self):
        token = credentials.read_bot_token(self.authority, self.pins, self.deny, home=self.home, repo=self.repo,
                                           now=int(time.time()))
        return botapi.BotApi(self.poster, token)

    def inject_token(self):
        token = credentials.read_bot_token(self.authority, self.pins, self.deny, home=self.home, repo=self.repo,
                                           now=int(time.time()))
        session = Path(self.root, "session")
        fd = os.open(session / "bot.key", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(token.value.reveal())

    def provision(self):
        self._steps("provision")

    def arm(self):
        self._steps("arm")

    def stop(self):
        Path(self.root, "session", "STOP").touch()
        if "app" in self.ids:
            self.run(["docker", "stop", "-t", "5", self.ids["app"]], timeout=30)
        try:
            os.unlink(Path(self.root, "session", "bot.key"))
        except FileNotFoundError:
            pass
        return botapi.postflight(self._api(), self.pins, self.deny)

    def teardown(self):
        """Remove only resources bearing this run's random label; verify the label inventory is empty."""
        label = next(s["label"] for s in self.plan["stack"]["teardown"] if s["id"] == "inventory-after")
        for cid in self.run(["docker", "container", "ls", "-a", "--filter", f"label={label}", "-q"], timeout=15).split():
            self.run(["docker", "rm", "-fv", cid], timeout=30)
        for nid in self.run(["docker", "network", "ls", "--filter", f"label={label}", "-q"], timeout=15).split():
            self.run(["docker", "network", "rm", nid], timeout=30)
        tgt.refuse(self.inventory(label), "owned cleanup left labelled resources")
        return "label inventory empty"


class PsqlOracle:
    """Independent read-only SQL through `docker exec psql` as the postgres superuser of the disposable cluster."""
    live = True

    def __init__(self, run, stack, user_id):
        self.run, self.stack, self.user_id = run, stack, user_id

    def _query(self, sql, **params):
        tgt.refuse(not sql.lstrip().upper().startswith("SELECT"), "oracle statements are read-only")
        for key, value in params.items():
            tgt.refuse(type(value) not in (int, str) or (isinstance(value, str) and "'" in value), "unsafe oracle parameter")
            sql = sql.replace(f"%({key})s", str(value) if type(value) is int else f"'{value}'")
        argv = ["docker", "exec", "-i", self.stack.ids["pg"], "psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1",
                "-U", "postgres", "-d", tgt.DB_NAME, "-c", sql]
        return self.run(argv, timeout=15).strip()

    def counts(self):
        return json.loads(self._query(e2e.ORACLE_SQL["counts"]))

    def tagged_rule(self, fragment):
        out = self._query(e2e.ORACLE_SQL["tagged_rule"] + " LIMIT 1", fragment=fragment)
        return json.loads(out) if out else None

    def owned_active(self):
        return self._query(e2e.ORACLE_SQL["owned_active"]).splitlines()

    def sent_to(self, user_id):
        return int(self._query(e2e.ORACLE_SQL["sent_slots_recipient"], user=user_id))


class DockerFaults:
    """Reviewed infrastructure faults on the run's own application container only."""
    live = True

    def __init__(self, run, stack, oracle, plan, *, sleep=time.sleep, monotonic=time.monotonic):
        self.run, self.stack, self.oracle, self.plan = run, stack, oracle, plan
        self.sleep, self.monotonic = sleep, monotonic
        self.applied = []

    def apply(self, kind, case_id):
        tgt.refuse(kind not in e2e.FAULTS, "unreviewed fault")
        app = self.stack.ids["app"]
        if kind == "pause-application":
            self.run(["docker", "pause", app], timeout=15)
        elif kind == "disconnect-egress":
            egress = self.stack.plan["stack"]["provision"][-1]["argv"][3]
            self.run(["docker", "network", "disconnect", egress, app], timeout=15)
        else:  # kill-application exactly while a slot is leased ('sending'): outcome unknown by construction
            end = self.monotonic() + 600
            while self.oracle.counts()["slots_sending"] < 1:
                tgt.refuse(self.monotonic() >= end, "slot never reached 'sending'")
                self.sleep(0.2)
            self.run(["docker", "kill", "--signal", "KILL", app], timeout=15)
        self.applied.append({"case": case_id, "kind": kind, "label": "reviewed-fault-injection"})

    def release(self, kind):
        if kind == "pause-application":
            self.run(["docker", "unpause", self.stack.ids["app"]], timeout=15)


def run_live(plan, manifest, values, env, *, home, repo, runner, http_client):
    """Exact authorized execution path. Returns (exit_code, summary)."""
    digest = env.get(e2e.GATE_ENV, "")
    reason = e2e.gate(env, plan, int(time.time()), **values)
    if reason:
        return environment.EXIT_REFUSED, {"refused": reason}
    authority = e2e.authority(values, digest)
    deny = credentials.load_deny(home)
    pins = credentials.Pins(manifest["bot_username"], values["bot_id"], values["user_id"])
    pins.validate(deny)
    credentials.describe_token_file(home, repo)
    session = credentials.check_session_file(home, repo)
    mtproto = credentials.read_mtproto(authority, home=home, repo=repo, now=int(time.time()))
    credentials.install_log_redaction(mtproto.api_hash)
    root = Path(env.get("UAT_TELEGRAM_ROOT", ""))
    tgt.refuse(not root.is_absolute() or not root.is_dir() or tgt.path_forbidden(root, home)
               or root.stat().st_mode & 0o077 or any(root.iterdir()), "run root must be an empty owner-only directory")
    (root / "session").mkdir(mode=0o700)
    (root / "session" / "STOP").touch()  # removed only by the reviewed arm phase
    environment.export_source(repo, values["candidate"], root / "source", runner, lambda: None)
    mapping = {"{NONCE}": tgt.Target.new_nonce(), "{ROOT}": str(root), "{UID}": str(os.getuid()),
               "{GID}": str(os.getgid()), "{HOST}": environment.DAEMON_ID, "{CANDIDATE}": values["candidate"]}
    stack = DockerStack(plan, runner, root, home=home, repo=repo, authority=authority, pins=pins, deny=deny,
                        poster=botapi.httpx_poster(http_client), mapping=mapping)
    oracle = PsqlOracle(runner, stack, pins.user_id)
    adapter = userclient.TelethonUserClient(session, mtproto, pins.bot_username, home=home, repo=repo)
    bounds = e2e.RUN_BOUNDS
    driver = userclient.Driver(adapter, pins, deny, stop_file=root / "session" / "STOP",
                               run_deadline=time.monotonic() + (values["window_end"] - int(time.time())),
                               retrieval=logic.RetrievalPlan(**bounds["retrieval"]), quiet_s=bounds["quiet_s"],
                               reply_window_s=bounds["reply_window_s"], run_messages=bounds["messages"],
                               run_callbacks=bounds["callbacks"])
    ports = e2e.Ports(stack, driver, oracle, DockerFaults(runner, stack, oracle, plan), live=True)
    summary = e2e.Executor(manifest, ports, pins, tag="L2" + secrets.token_hex(3)).run(values["run"])
    return (0 if summary["level2_pass"] else 1), summary
