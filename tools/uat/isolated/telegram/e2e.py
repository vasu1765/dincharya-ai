"""Level 2 dedicated Telegram end-to-end: manifest, plan template, digest gate and executor over injected ports.

Nothing here contacts a network by itself. The executor drives four ports: `stack` (fresh isolated synthetic DB, test
bot application, signed relay), `user` (userclient.Driver over an adapter), `oracle` (independent read-only SQL
snapshots, see receipts.py) and `faults` (reviewed infrastructure fault injection with verified effect).

Evidence provenance is decided ONCE, from the exact runtime types of the ports and the runtime token that only
`live.run_live` holds; fakes are always `fake-transport`. Per-run summaries carry no Level 2 claim: `level2_verdict`
aggregates the mandatory profiles (main, fault-presend, fault-unknown) and is the only Level 2 verdict.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
import re
from pathlib import Path
import time
from zoneinfo import ZoneInfo

from .. import environment
from .. import target as tgt
from . import botapi, boundary, correlate, l2r_protocol, logic, receipts
from .config import BOT_USERNAME
from .credentials import CREDENTIAL_DIR, DENY_PINS, MTPROTO_NAME, SESSION_NAME, TOKEN_NAME, Pins, RunAuthority
from .receipts import COUNT_KEYS, BindingFailed, Inconclusive
from .userclient import CaseLimits, DriverRefused, UncertainOutcome

REPO = environment.REPO
MANIFEST = "tools/uat/isolated/telegram-e2e-manifest.json"
CIVIL_MANIFEST = "tools/uat/isolated/civil-functional-manifest.json"
LUNAR_MANIFEST = "tools/uat/isolated/lunar-functional-manifest.json"
PLAN_MODE = "telegram-e2e"
ALLOW_ENV, ALLOW_VALUE = "UAT_TELEGRAM_ALLOW", "dedicated-bot-network"
GATE_ENV = "UAT_TELEGRAM_PLAN_SHA256"
IST = ZoneInfo("Asia/Kolkata")
EVIDENCE = ("live-telegram", "reviewed-fault-injection", "offline-negative-evidence")
CATEGORIES = ("identity", "lookup", "civil-scheduling", "lunar-scheduling", "preference", "clarification",
              "proposal-reject", "modification-cancellation", "pause-resume", "conflict", "expiry", "stale-callback",
              "duplicate-callback", "wrong-origin-callback", "foreign-actor", "reminder-delivery", "transport-failure",
              "late-reply", "unknown-outcome", "lunar-lifecycle")
REQUIRED_CATEGORIES = frozenset(CATEGORIES) - {"lunar-lifecycle"}
OFFLINE_ONLY_CATEGORIES = frozenset({"foreign-actor"})
MANDATORY_RUNS = ("main", "fault-presend", "fault-unknown")
ACTIONS = ("send", "click", "await", "wait", "fault", "recover")
DATE_SPEC = re.compile(r"tomorrow|due|next|lunar-first|20[0-9]{2}-[01][0-9]-[0-3][0-9]|next-weekday:[0-6]"
                       r"|next-annual:[01][0-9]-[0-3][0-9]|next-month-day:(?:[1-9]|[12][0-9]|3[01])")
CHANGES = ("cancel", "transition")   # previews of a change to an existing rule: bound by their target, not by a date
FAULTS = ("pause-application", "disconnect-egress", "kill-application")
STRUCTURAL = ("preview", "rules-page", "paused-page", "conflict-preview")
TELEGRAM_CIDRS = ("149.154.160.0/20", "91.108.4.0/22", "91.108.8.0/22", "91.108.12.0/22", "91.108.16.0/22",
                  "91.108.20.0/22", "91.108.56.0/22", "91.105.192.0/23", "185.76.151.0/24")
MTPROTO_DCS = {1: "149.154.175.53", 2: "149.154.167.51", 3: "149.154.175.100", 4: "149.154.167.91", 5: "91.108.56.130"}
RUN_BOUNDS = {"messages": 40, "callbacks": 30, "max_cases": 24, "max_wait_s": 1000, "max_window_s": 7200,
              "quiet_s": 4, "reply_window_s": 60, "rpc_timeout_s": 10,
              "retrieval": {"max_rows": 12, "max_polls": 20, "deadline_s": 120, "poll_interval_s": 2},
              "await": {"max_polls": 60, "deadline_s": 1000, "poll_interval_s": 15}}
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
RULE_DATA = re.compile(rf"rule/{UUID}")
CONFLICT_DATA = re.compile(r"(approve|cancel|inspect|page)\|([A-Za-z0-9_-]{1,40})\|([1-9][0-9]{0,3})")
CONFLICT_HEAD = re.compile(r"Conflicts: Page ([1-9][0-9]*) of ([1-9][0-9]*) \(([1-9][0-9]*) total\)(?:, times in IST)?(?:\n|$)")
CONFLICT_LABELS = {"Details": "inspect", "Don’t save": "cancel", "Save anyway": "approve"}


class PlanRefused(tgt.TargetRefused):
    """Manifest, plan, gate or binding is not the reviewed one."""


class Blocked(Exception):
    """A genuine infrastructure/authority blocker: reported exactly, never simulated."""


def refuse(condition, message):
    if condition:
        raise PlanRefused(message)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


# --- manifest -----------------------------------------------------------------------------------------------------
def l1_case_ids(repo=REPO):
    civil = json.loads(Path(repo, CIVIL_MANIFEST).read_text())
    lunar = json.loads(Path(repo, LUNAR_MANIFEST).read_text())
    ids = {c["id"] for mode in ("civil-functional", "civil-worker") for c in civil[mode]["cases"]}
    return ids | {c["id"] for c in lunar["cases"]}


def _check_step(cid, step, known, captures):
    refuse(step["action"] not in ACTIONS, f"{cid}: unknown action")
    if step["action"] in ("send", "click", "await"):
        refuse(step["expect"] not in known, f"{cid}: unknown expectation {step['expect']}")
    if step["action"] == "click":
        refuse(step["target"] not in captures or step.get("from", step["target"]) not in captures,
               f"{cid}: click target not captured earlier in the same case")
        refuse(step.get("mode") not in (None, "duplicate", "stale", "wrong-origin"), f"{cid}: click mode")
        refuse(step["control"] not in ("confirm", "cancel", "conflict-approve")
               and not (step["control"].startswith("label:") and "match" in step), f"{cid}: unknown control")
    if step["action"] in ("send", "click") and step["expect"] in ("preview", "conflict-preview"):
        refuse("capture" not in step, f"{cid}: every preview is captured and bound")
        refuse(step.get("change") not in (None, *CHANGES), f"{cid}: unknown change binding")
        if step.get("change"):
            refuse(step["action"] != "click" or "date" in step or "at" in step,
                   f"{cid}: a change preview is a rule-control press bound to its target, with no own date")
            refuse((step["change"] == "transition") != ("transition" in step)
                   or step.get("transition", "pause") not in ("pause", "resume"),
                   f"{cid}: a transition preview names its exact action (pause or resume)")
        else:
            refuse(step.get("at") != "due" and not re.fullmatch(r"[0-2][0-9]:[0-5][0-9]", str(step.get("at"))),
                   f"{cid}: every preview declares its time")
            refuse(not DATE_SPEC.fullmatch(str(step.get("date"))), f"{cid}: every preview declares its date")
    if step["action"] == "recover":
        refuse(step.keys() != {"action"}, f"{cid}: recover takes no parameters")
    if step["action"] in ("wait", "await"):
        seconds = step["seconds"] if step["action"] == "wait" else step["timeout_s"]
        refuse(not 0 < seconds <= RUN_BOUNDS["max_wait_s"], f"{cid}: wait bound")
        refuse(step["action"] == "wait" and step.get("deliveries", 0) not in (0, "0-or-1"), f"{cid}: wait deliveries")
    if "capture" in step:
        captures.add(step["capture"])


def load_manifest(repo=REPO, raw=None):
    raw = Path(repo, MANIFEST).read_bytes() if raw is None else raw
    m = json.loads(raw)
    refuse(m.get("mode") != PLAN_MODE or m.get("bot_username") != BOT_USERNAME, "manifest mode or bot differs")
    cases = {c["id"]: c for c in m["cases"]}
    refuse(len(cases) != len(m["cases"]) or len(cases) > RUN_BOUNDS["max_cases"], "duplicate or too many case ids")
    known_l1 = l1_case_ids(repo)
    known = (set(m["receipt_classes"]) | set(logic.REPLY_CLASSES) | set(STRUCTURAL)
             | {"answer-only", "refused-or-no-effect", "late", "none"})
    for case in m["cases"]:
        cid = case["id"]
        refuse(not re.fullmatch(r"L2-[A-Z0-9-]{3,40}", cid), f"{cid}: case id format")
        refuse(case["category"] not in CATEGORIES or case["evidence"] not in EVIDENCE, f"{cid}: category/evidence")
        refuse(not case["l1"] or not set(case["l1"]) <= known_l1, f"{cid}: every case maps to existing L1 case ids")
        CaseLimits(**case["limits"])
        sends = sum(s["action"] == "send" for s in case["steps"])
        clicks = sum(s["action"] == "click" for s in case["steps"])
        refuse(sends > case["limits"]["messages"] or clicks > case["limits"]["callbacks"], f"{cid}: steps exceed limits")
        refuse(case["evidence"] == "offline-negative-evidence" and (case["steps"] or not case.get("offline_tests")),
               f"{cid}: offline negative evidence has no live steps and cites offline tests")
        refuse(case["evidence"] != "offline-negative-evidence" and not case["steps"], f"{cid}: live case without steps")
        refuse((case["evidence"] == "reviewed-fault-injection") != ("fault" in case), f"{cid}: fault label mismatch")
        captures = set()
        for step in case["steps"]:
            _check_step(cid, step, known, captures)
        if "fault" in case:
            refuse(case["fault"]["kind"] not in FAULTS, f"{cid}: unreviewed fault kind")
            refuse(case["fault"]["kind"] != "pause-application" and case["fault"].get("rule") not in captures,
                   f"{cid}: delivery faults name the captured rule they act on")
            names = [st["action"] for st in case["steps"]]
            refuse(case["fault"]["kind"] != "pause-application" and "await" in names[names.index("fault"):],
                   f"{cid}: a faulted slot stays quarantined as uncertain (OD-25); no later delivery of it is expected")
            refuse(case["fault"]["kind"] != "pause-application" and not (
                "fault" in names and "recover" in names and names.index("fault") < names.index("recover")),
                f"{cid}: a delivery fault is followed by an explicit recovery step")
        for key in case.get("db", {}):
            refuse(key not in COUNT_KEYS, f"{cid}: unknown oracle key {key}")
        refuse(case["evidence"] != "offline-negative-evidence" and "cursor" not in case["db"],
               f"{cid}: every live case asserts the exact inbound update count")
        refuse(any(s["action"] == "await" for s in case["steps"]) and case.get("delivery", {}).get("capture") not in captures,
               f"{cid}: an awaited delivery names its captured rule")
    listed = [cid for run in m["runs"].values() for cid in run]
    refuse(set(listed) != set(cases), "every case belongs to a run and every run case exists")
    refuse(not set(MANDATORY_RUNS) <= set(m["runs"]), "a mandatory run profile is missing")
    for name, run in m["runs"].items():
        refuse(len(set(run)) != len(run), f"run {name} repeats a case")
        for kind in ("messages", "callbacks"):
            refuse(sum(cases[cid]["limits"][kind] for cid in run) > RUN_BOUNDS[kind], f"run {name} exceeds the {kind} budget")
        terminal = [cid for cid in run if cases[cid].get("terminal")]
        refuse(len(terminal) > 1 or (terminal and run[-1] != terminal[0]), f"run {name}: one terminal case, last")
        for cid in run:
            for need in cases[cid].get("requires", ()):
                refuse(need not in run or run.index(need) > run.index(cid), f"{cid}: requirement order in {name}")
    refuse(not REQUIRED_CATEGORIES <= {c["category"] for c in m["cases"]}, "manifest misses a required category")
    return m, sha256(raw)


# --- plan ---------------------------------------------------------------------------------------------------------
BOT_ID_T, USER_ID_T, START_T, END_T, RUN_T = "{BOT_ID}", "{TEST_USER_ID}", "{WINDOW_START}", "{WINDOW_END}", "{RUN}"
BOT_API_T = "{BOT_API_IPV4}"
PLACEHOLDER = re.compile(r"\{[A-Z][A-Z0-9_]*\}")   # template placeholders only; Docker's {{.ID}} is not one


def _migrations(repo):
    """Reuse the reviewed, pinned migration chain (base, release, Gregorian, lunar windows) of the native plans."""
    try:
        plan = environment.build_plan(repo, mode=environment.LUNAR_MODE)
    except (tgt.TargetRefused, OSError, ValueError, KeyError) as exc:
        return [], f"migration chain unavailable offline ({type(exc).__name__})"
    steps = [{"id": s["id"], "stdin_file": s["stdin_file"], "stdin_sha256": s["stdin_sha256"]}
             for s in plan["steps"] if s["id"].startswith("migrate-")]
    return steps, plan.get("fixture_blocker")


def _lunar_inputs(repo):
    from .. import lunar_fixture

    try:
        inputs = lunar_fixture.plan_inputs(repo)
        if inputs.get("fixture_index_sha256"):       # the independent expected-first-date producer (no application code)
            inputs = inputs | lunar_fixture.expected_inputs(repo)
        return inputs
    except (tgt.TargetRefused, OSError, ValueError, KeyError) as exc:
        return {"fixture_blocker": f"lunar fixture inputs unavailable ({type(exc).__name__})"}


HELPER_SOURCE = "tools/uat/isolated/telegram/netns_helper.py"
HELPER_PATH = "/usr/local/libexec/dincharya-l2-netns"
HELPER_VECTORS = ("apply app|post <container-id> <nonce> <bot-api-ipv4> <challenge>",
                  "readback app|post <container-id> <nonce> <challenge>", "readback client <nonce> <challenge>")


def nft_ruleset(destinations):
    """The fixed default-deny egress policy. `destinations` is [(ipv4, port)] (a bare string means port 443). The
    root-owned helper renders the identical text from its own derivations; a test pins the two together."""
    pairs = sorted((d, 443) if isinstance(d, str) else tuple(d) for d in destinations)
    lines = ["table inet l2", "delete table inet l2", "table inet l2 {", " chain out {",
             "  type filter hook output priority 0; policy drop;", '  oifname "lo" accept']
    lines += [f"  ip daddr {ip} tcp dport {port} accept" for ip, port in pairs]
    return "\n".join(lines + [" }", "}", ""])


def sudoers_line(user="<run-user>"):
    """The single owner-installed sudoers rule: five fixed vectors, each argument position restricted to its own
    character class (sudoers globs cannot bound length or forbid spaces, so the helper re-validates every argument and
    ALSO requires the owner's root-owned per-run authorization record before it does anything)."""
    hexs, ipv4 = "[0-9a-f]*", "[0-9].[0-9]*.[0-9]*.[0-9]*"
    rules = [f"{HELPER_PATH} apply {role} {hexs} {hexs} {ipv4} {hexs}" for role in ("app", "post")]
    rules += [f"{HELPER_PATH} readback {role} {hexs} {hexs} {hexs}" for role in ("app", "post")]
    rules.append(f"{HELPER_PATH} readback client {hexs} {hexs}")
    return f"{user} ALL=(root) NOPASSWD: " + ", ".join(rules)


def build_plan(repo=REPO, raw=None):
    """(plan, manifest) from ONE read of the manifest bytes (`raw`), rendered from the source tree `repo` (the verified
    commit export at execution time)."""
    manifest, manifest_sha = load_manifest(repo, raw)
    return _build_plan(repo, manifest, manifest_sha), manifest


def _build_plan(repo, manifest, manifest_sha):
    migrations, fixture_blocker = _migrations(repo)
    lunar = _lunar_inputs(repo)
    helper_sha = sha256(Path(repo, HELPER_SOURCE).read_bytes())
    label = "org.dincharya.uat-telegram={NONCE}"
    prefix = "dincharya-uat-telegram-{NONCE}"
    botapi_module = ["python", "-B", "-s", "-m", "tools.uat.isolated.telegram.botapi"]
    botapi_exec = ["docker", "exec", "{APP_CID}", *botapi_module]
    stack = {
        "provision": [
            {"id": "daemon-check", "argv": ["docker", "info", "--format", "{{.ID}}"], "expect_stdout": environment.DAEMON_ID},
            *[{"id": f"image-check-{r}", "argv": ["docker", "image", "inspect", "--format", "{{.Id}}", i], "expect_stdout": i}
              for r, i in (("pg", tgt.PG_IMAGE), ("app", tgt.APP_IMAGE))],
            {"id": "inventory-before", "internal": "label-inventory-empty", "label": label},
            {"id": "network-private", "argv": ["docker", "network", "create", "--internal", "--label", label,
                                               f"{prefix}-private"], "create": "network:private"},
            {"id": "network-egress", "argv": ["docker", "network", "create", "--label", label, f"{prefix}-egress"],
             "create": "network:egress"},
            {"id": "pg-key", "internal": "fresh random PostgreSQL password -> {ROOT}/pg/password (0600, tmpfs)"},
            {"id": "start-postgres", "argv": ["docker", "run", "-d", "--pull", "never", "--label", label,
                                              "--name", f"{prefix}-pg", "--network", f"{prefix}-private",
                                              "--network-alias", "db", "--read-only", "--user", "{UID}:{GID}",
                                              "--tmpfs", "/var/lib/postgresql/data:rw,size=384m,nosuid,nodev,uid={UID},gid={GID},mode=0700",
                                              "--tmpfs", "/var/run/postgresql:rw,size=1m,uid={UID},gid={GID},mode=0700",
                                              "--tmpfs", "/tmp:rw,size=32m,noexec", "-v", "{ROOT}/pg:/run/pg:ro",
                                              "--security-opt", "no-new-privileges", "--memory", "512m",
                                              "--pids-limit", "128", "-e", "POSTGRES_HOST_AUTH_METHOD=scram-sha-256",
                                              "-e", "POSTGRES_PASSWORD_FILE=/run/pg/password",
                                              "-e", f"POSTGRES_DB={tgt.DB_NAME}", tgt.PG_IMAGE], "create": "pg"},
            {"id": "wait-ready", "internal": "ready", "timeout_s": 60},
            {"id": "remove-pg-key", "internal": "unlink {ROOT}/pg/password once the cluster is initialized"},
            {"id": "identity-check", "internal": "fresh-cluster-identity", "sql": environment.IDENTITY_SQL},
            *[{"id": s["id"], "internal": "migrate", "stdin_file": s["stdin_file"], "stdin_sha256": s["stdin_sha256"]}
              for s in migrations],
            {"id": "route-check", "internal": "oracle routes: conflict router and Gregorian recurrence installed",
             "sql": receipts.ROUTE_SQL},
            {"id": "lunar-fixture", "internal": "publish the pinned lunar-functional fixture pack (lunar_fixture)",
             "inputs": "plan.lunar_fixture"},
            {"id": "role-keys", "internal": "fresh-random-role-passwords", "roles": ["personal_gateway", "personal_worker"],
             "storage": "{ROOT}/session (tmpfs) 0600, never logged"},
            {"id": "start-relay", "internal": "dedicated synthetic signed relay (tests/integration/beta_relay_journey.install)",
             "network": "private only"},
            {"id": "start-app", "argv": ["docker", "run", "-d", "--pull", "never", "--label", label, "--name", f"{prefix}-app",
                                         "--network", f"{prefix}-private", "--network-alias", "app", "--read-only",
                                         "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "{UID}:{GID}",
                                         "--dns", "127.0.0.1", "--add-host", f"api.telegram.org:{BOT_API_T}",
                                         "-v", "{ROOT}/source:/candidate:ro", "-v", "{ROOT}/session:/run/l2:ro",
                                         "-w", "/candidate", "-e", "PYTHONPATH=/candidate", "--entrypoint", "sleep",
                                         tgt.APP_IMAGE, "infinity"], "create": "app"},
            {"id": "app-pid", "argv": ["docker", "inspect", "--format", "{{.State.Pid}}", "{APP_CID}"], "create": "pid"},
            {"id": "helper-check", "internal": "installed privileged helper is root-owned, not group/world writable and "
             "byte-identical to the pinned export source (plan.privileged_helper.sha256)"},
            *[{"id": f"{role}-ip", "argv": ["docker", "inspect", "--format",
                                             "{{(index .NetworkSettings.Networks \"" + f"{prefix}-private" + "\").IPAddress}}",
                                             f"{prefix}-{role}"], "capture": f"ip:{role}"} for role in ("pg", "relay")],
            {"id": "app-boundary-apply", "argv": ["sudo", "-n", HELPER_PATH, "apply", "app", "{APP_CID}", "{NONCE}",
                                                    BOT_API_T, "{CHALLENGE}"],
             "note": "fixed-policy helper: verifies daemon, container id, name, label, image, cgroup and namespace "
                     "independently, opens the namespace once and applies only the pinned ruleset through that handle; "
                     "no rule text is supplied by the caller",
             "verify": "boundary.verify_fresh_readback(app): challenge, freshness, container/run/pid, namespace distinct, "
                       "destinations == {bot api:443, own pg:5432, own relay:5678}"},
            {"id": "connect-egress", "argv": ["docker", "network", "connect", f"{prefix}-egress", "{APP_CID}"],
             "note": "only the confined application namespace joins the egress bridge; PG and relay stay internal"},
            {"id": "app-attached-check", "argv": ["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", "{APP_CID}"],
             "verify": f"the container is attached to exactly {prefix}-private and {prefix}-egress"},
            {"id": "app-boundary-readback", "argv": ["sudo", "-n", HELPER_PATH, "readback", "app", "{APP_CID}", "{NONCE}",
                                                       "{CHALLENGE}"],
             "verify": "FRESH privileged readback through an open namespace handle AFTER the egress bridge attached; "
                       "never a saved file"},
        ],
        "arm": [
            {"id": "synthetic-authority", "internal": "package-A reviewed authority/cutover path for recipient "
             f"{USER_ID_T} and bot {BOT_ID_T}", "blocked_until": "package A adopted planned-cutover profile"},
            {"id": "custody", "internal": "daily_launcher.provision --custody-root/--custody-sha256 (package A custody)",
             "blocked_until": "package A custody root and digest for the synthetic recovery schema"},
            {"id": "approval-file", "internal": "botapi.approval_bytes -> {ROOT}/session/approval.json (0600); re-read "
             "and verified against the pins; beta.authority read back == (recipient {TEST_USER_ID}, bot {BOT_ID}, enabled)"},
            {"id": "release-window", "argv": ["python3", "-I", "-B", "{ROOT}/source/scripts/daily-release-config.py",
                                              "release", "--manifest", "{ROOT}/session/approval.json",
                                              "--revision", "{CANDIDATE}", "--host", "{HOST}"],
             "pipe_to": "psql (the helper only prints SQL; its output is applied in one transaction)"},
            {"id": "inject-bot-key", "internal": "credentials.read_bot_token -> {ROOT}/session/bot.key (0600 tmpfs)",
             "rule": "token read only inside the approved window; never argv/env/log; unlinked at stop unconditionally"},
            {"id": "bot-preflight", "argv": [*botapi_exec, "preflight", "--key", "/run/l2/bot.key", "--bot-id", BOT_ID_T,
                                             "--user-id", USER_ID_T, "{DRAIN_START}"],
             "timeout_s": botapi.PREFLIGHT_BUDGET_S,
             "verify": "botapi.evaluate_preflight (exact pins, no webhook, zero pending, three empty 25 s probes, grant)"},
            {"id": "start-application", "argv": ["docker", "exec", "-d", "{APP_CID}", "python", "-B", "-m",
                                                 "dincharya.daily_live", "--authorized-root", "/run/l2",
                                                 "--revision", "{CANDIDATE}", "--host", "{HOST}"]},
        ],
        "stop": [
            {"id": "stop-file", "internal": "touch {ROOT}/session/STOP (daily_live exits on STOP)"},
            {"id": "wait-application-exit", "argv": ["docker", "top", "{APP_CID}", "-o", "pid,comm"], "timeout_s": 30,
             "note": "skipped when the verified container state is already not running (killed application)"},
            {"id": "stop-application", "argv": ["docker", "stop", "-t", "5", "{APP_CID}"],
             "note": "the application (and its worker) is stopped BEFORE the postflight, never needed for it"},
            {"id": "post-start", "argv": ["docker", "run", "-d", "--pull", "never", "--label", label, "--name", f"{prefix}-post",
                                          "--network", "none", "--read-only", "--cap-drop", "ALL",
                                          "--security-opt", "no-new-privileges", "--user", "{UID}:{GID}", "--dns", "127.0.0.1",
                                          "--add-host", f"api.telegram.org:{BOT_API_T}", "-v", "{ROOT}/source:/candidate:ro",
                                          "-v", "{ROOT}/post:/run/l2:ro", "-w", "/candidate", "-e", "PYTHONPATH=/candidate",
                                          "--entrypoint", "sleep", tgt.APP_IMAGE, "infinity"], "create": "post",
             "note": "separately confined postflight process: started WITHOUT any network and with an EMPTY key mount"},
            {"id": "post-pid", "argv": ["docker", "inspect", "--format", "{{.State.Pid}}", "{POST_CID}"], "create": "post-pid"},
            {"id": "post-boundary-apply", "argv": ["sudo", "-n", HELPER_PATH, "apply", "post", "{POST_CID}", "{NONCE}",
                                                      BOT_API_T, "{CHALLENGE}"],
             "verify": "fresh readback while the container still has no interface: destinations == {bot api:443} only"},
            {"id": "connect-post-egress", "argv": ["docker", "network", "connect", f"{prefix}-egress", "{POST_CID}"],
             "note": "egress is attached only AFTER the verified policy exists; docker refusing this fails the step closed"},
            {"id": "post-attached-check", "argv": ["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", "{POST_CID}"],
             "verify": f"the container is attached to exactly none and {prefix}-egress"},
            {"id": "post-boundary-readback", "argv": ["sudo", "-n", HELPER_PATH, "readback", "post", "{POST_CID}", "{NONCE}",
                                                         "{CHALLENGE}"],
             "verify": "fresh readback AFTER attachment, same namespace identity as the apply"},
            {"id": "post-key", "internal": "ONLY now copy bot.key into {ROOT}/post/bot.key (0600, exclusive create): the "
             "key is exposed to the postflight container only after the policy and attachment are verified; no role "
             "key, approval or STOP file is ever mounted into it"},
            {"id": "bot-postflight", "argv": ["docker", "exec", "{POST_CID}", *botapi_module, "postflight", "--key",
                                              "/run/l2/bot.key", "--bot-id", BOT_ID_T, "--user-id", USER_ID_T],
             "verify": "botapi.evaluate_postflight: resolved | unresolved (reported, never 'none' by assumption)"},
            {"id": "stop-post", "argv": ["docker", "stop", "-t", "5", "{POST_CID}"]},
            {"id": "remove-secrets", "internal": "unlink bot.key, post/bot.key and role keys in a finally block"},
        ],
        "teardown": [
            {"id": "owned-cleanup", "internal": "remove ONLY the recorded container/network ids after reading back "
             "their run label; report counts and fixed status codes"},
            {"id": "inventory-after", "internal": "label-inventory-empty", "label": label},
        ],
    }
    plan = {
        "plan_version": 2, "mode": PLAN_MODE, "assignment": manifest["assignment"], "candidate": environment.CAND_T,
        "manifest": {"path": MANIFEST, "sha256": manifest_sha, "runs": manifest["runs"],
                     "cases": {c["id"]: {"l1": c["l1"], "evidence": c["evidence"], "limits": c["limits"]}
                               for c in manifest["cases"]}},
        "identities": {"bot_username": BOT_USERNAME, "bot_id": BOT_ID_T, "test_user_id": USER_ID_T,
                       "recipient_allowlist": [USER_ID_T], "deny_pins": "$HOME/" + str(DENY_PINS)},
        "window": {"start": START_T, "end": END_T, "max_s": RUN_BOUNDS["max_window_s"], "run": RUN_T},
        "network_boundary": {
            "principals": {
                "app": {"destinations": [{"name": "bot_api", "ip": BOT_API_T, "port": boundary.APP_PORTS["bot_api"]},
                                         {"name": "db", "ip": "<the run's own pg container>", "port": boundary.APP_PORTS["db"]},
                                         {"name": "relay", "ip": "<the run's own relay container>",
                                          "port": boundary.APP_PORTS["relay"]}],
                        "dns": "none (--add-host pin)",
                        "readback": "fresh helper readback through an open namespace handle, after the egress attach"},
                "client": {"destinations": [{"ip": ip, "port": 443} for ip in sorted(MTPROTO_DCS.values())],
                           "readback": "fresh helper readback of this process's own namespace; inode == "
                                       "/proc/self/ns/net; challenge-bound; never a saved file"},
            },
            "mtproto_dcs": {str(k): v for k, v in MTPROTO_DCS.items()}, "telegram_cidrs": list(TELEGRAM_CIDRS),
            "bot_api_ipv4": BOT_API_T,
            "ruleset_template": nft_ruleset([("<bot_api>", 443), ("<db>", 5432), ("<relay>", 5678)]),
            "rule": "default-deny output (policy drop); only the listed (IPv4, TCP port) pairs; no IPv6; the host never "
                    "opens a Bot API connection (preflight/postflight run inside the confined app namespace)"},
        "privileged_helper": {"installed_path": HELPER_PATH, "source": HELPER_SOURCE, "sha256": helper_sha,
                              "argument_vectors": list(HELPER_VECTORS), "sudoers": sudoers_line(),
                              "rule": "the only privileged entry point; fixed policy; no caller-supplied rule text, PID "
                                      "or path; verifies container, daemon, run label and namespace itself"},
        "lunar_fixture": lunar, "bounds": RUN_BOUNDS,
        "credentials": {"token": f"$HOME/{CREDENTIAL_DIR / TOKEN_NAME}", "mtproto": f"$HOME/{CREDENTIAL_DIR / MTPROTO_NAME}",
                        "session": f"$HOME/{CREDENTIAL_DIR / SESSION_NAME}", "directory_mode": "0700", "file_mode": "0600",
                        "grant": "$HOME/.config/dincharya-acceptance/grants/<approval digest>.grant (single use)",
                        "rule": "validated at open time via directory descriptors; read only inside the approved "
                                "window after the grant is consumed; never in argv, env, logs or reports"},
        "isolation": {"database": f"fresh tmpfs PG17 {tgt.DB_NAME} on an internal bridge; no personal DB",
                      "n8n": "dedicated synthetic relay only; no personal n8n workflow",
                      "bot": "dedicated acceptance bot only; personal bot refused by username and deny pins",
                      "user": "dedicated non-personal test account session only; personal account refused by deny pins",
                      "storage": "run root must be an owner-only directory on tmpfs (verified via mountinfo)",
                      "driver": "host driver re-executed with -I from the verified commit export only"},
        "oracle_sql": {"snapshot": receipts.SNAPSHOT_SQL, "routes": receipts.ROUTE_SQL},
        "stack": stack, "migration_count": len(migrations),
        "fault_injection": {"kinds": list(FAULTS), "label": "reviewed-fault-injection",
                            "rule": "applied only at the declared step; each fault's effect is read back (pause state, "
                                    "network membership, container exit) and proven in the database, else the case "
                                    "is INCONCLUSIVE-FAULT; terminal faults end their run"},
        "cleanup": ["STOP, wait for application exit, bot postflight, container stop; secrets unlinked in finally",
                    "remove only recorded ids after reading back their run label; report counts and fixed codes",
                    "never delete chat history or messages; never contact any other user or chat",
                    "local private evidence retained; sanitized summary only (no titles, tokens or message text)"],
        "open_decisions": [],
    }
    blockers = {k: v for k, v in (("migrations", fixture_blocker), ("lunar_fixture", lunar.get("fixture_blocker"))) if v}
    if blockers:
        plan["blockers"] = blockers
    return plan


def template_digest(plan):
    return environment.plan_digest(plan)


def binding(plan, *, candidate, bot_id, user_id, window_start, window_end, run, bot_api_ipv4, drain_start=False, tree):
    refuse(not environment.COMMIT.fullmatch(str(candidate)), "candidate must be a 40-hex commit")
    refuse(not re.fullmatch(r"[0-9a-f]{40}", str(tree)), "the candidate's git tree id is part of the approval")
    refuse(any(type(v) is not int or v <= 0 for v in (bot_id, user_id, window_start, window_end)), "numeric bindings")
    refuse(bot_id == user_id, "bot and test user differ")
    refuse(not 0 < window_end - window_start <= RUN_BOUNDS["max_window_s"], "window out of bounds")
    refuse(run not in plan["manifest"]["runs"] or run == "offline", "unknown or non-live run")
    refuse(type(drain_start) is not bool, "drain_start must be a boolean decision")
    try:
        ip = boundary.approved_ipv4(bot_api_ipv4, TELEGRAM_CIDRS)
    except boundary.BoundaryRefused as exc:
        raise PlanRefused(f"bot API address: {exc}") from None
    return {"template": template_digest(plan), "candidate": candidate, "bot_id": bot_id, "test_user_id": user_id,
            "window_start": window_start, "window_end": window_end, "run": run, "bot_api_ipv4": ip,
            "drain_start": drain_start, "tree": tree}


def approval_digest(plan, **values):
    return sha256(environment.canonical(binding(plan, **values)).encode("ascii"))


def lunar_clock_ok(plan, run, window_start, window_end):
    """Runs with lunar cases need the pinned fixture and a window entirely inside the fixture clock (IST dates)."""
    if not any(c.startswith("L2-LUNAR-") for c in plan["manifest"]["runs"][run]):
        return None
    pins = plan.get("lunar_fixture") or {}
    if pins.get("fixture_blocker") or not pins.get("fixture_index_sha256"):
        return "lunar fixture pins are unavailable for a run with lunar cases"
    first, last = (date.fromisoformat(d) for d in pins["fixture_clock_ist_half_open"])
    days = {datetime.fromtimestamp(t, IST).date() for t in (window_start, window_end - 1)}
    return None if all(first <= d < last for d in days) else "run window is outside the lunar fixture clock"


def gate(env, plan, now, **values):
    """Two-factor network gate: allow value AND exact approval digest; window open now; lunar clock satisfied."""
    if env.get(ALLOW_ENV) != ALLOW_VALUE:
        return f"{ALLOW_ENV} must equal {ALLOW_VALUE}"
    try:
        wanted = approval_digest(plan, **values)
    except (PlanRefused, KeyError, TypeError) as exc:
        return str(exc)
    if env.get(GATE_ENV) != wanted:
        return f"{GATE_ENV} must equal the approved digest for these exact bindings"
    if not values["window_start"] <= now < values["window_end"]:
        return "outside the approved window"
    return lunar_clock_ok(plan, values["run"], values["window_start"], values["window_end"])


# --- classification -----------------------------------------------------------------------------------------------
def classify(text, buttons, manifest):
    """Reply class from text AND controls. Controls are recognised only in the exact shapes the application emits:
    a Confirm/Cancel pair on one proposal (preview), a rule page (`Your schedules · page`, `rule/<uuid>` controls
    labelled Modify/Cancel/Pause n), the paused page (`Resume <title>`,
    `Cancel <title>`), or a conflict disclosure page
    (`Conflicts: Page i of N`, Details/Don’t save and, on the last page only, Save anyway)."""
    text = text or ""
    if buttons:
        labels, datas = [b[0] for b in buttons], [b[1] for b in buttons]
        if any(d is None for d in datas) or len(set(datas)) != len(datas):
            return "malformed-controls"
        if logic.exact_pair(datas):
            return "preview"
        if all(RULE_DATA.fullmatch(d) for d in datas):
            if re.match(r"Your schedules(?: matching .+)? · page ", text) and all(
                    re.fullmatch(r"(Modify|Cancel|Pause) [1-9][0-9]*", label) for label in labels):
                return "rules-page"
            if re.match(r"Paused schedules(?:\n|$)", text) and all(
                    re.fullmatch(r"(?:Resume|Cancel) .+", label, re.S) for label in labels):
                return "paused-page"
        lines = text.splitlines()
        headings = [i for i, line in enumerate(lines) if line.startswith("Conflicts: Page")]
        head = None
        if len(headings) == 1:
            i = headings[0]
            if i == 0 or (i >= 2 and lines[0] and not lines[i - 1]):
                head = CONFLICT_HEAD.fullmatch(lines[i])
        parsed = [CONFLICT_DATA.fullmatch(d) for d in datas]
        if head and all(parsed):
            page, pages = int(head.group(1)), int(head.group(2))
            want = {"Details", "Don’t save"} | ({"Save anyway"} if page == pages else set())
            if (page <= pages and set(labels) == want and len(labels) == len(want)
                    and len({p.group(2) for p in parsed}) == 1
                    and all(int(p.group(3)) == page and CONFLICT_LABELS.get(label) == p.group(1)
                            for label, p in zip(labels, parsed))):
                return "conflict-preview"
        return "malformed-controls"
    if re.search(manifest["receipt_classes"]["lunar-first-occurrence"], text):
        return "lunar-first-occurrence"      # it is also a question, so it is named before the general classes
    base = logic.classify_text(text, ())
    if base != "unclassified":
        return base
    for name, pattern in manifest["receipt_classes"].items():
        if re.search(pattern, text):
            return name
    return "unclassified"


def render_text(text, tag, due):
    out = text.replace("{tag}", tag).replace("{due_date}", f"{due:%Y-%m-%d}").replace("{due_time}", f"{due:%H:%M}")
    refuse("{" in out or "}" in out, "unrendered placeholder in a case text")
    return out


def expected_date(spec, start, at, due):
    """The exact civil date a preview must state, from the case's declared `date` spec, the instant the request was made
    (`start`, IST) and the declared clock `at` (HH:MM). `rule` and `lunar-first` carry no computable date here."""
    if spec == "tomorrow":
        return (start + timedelta(days=1)).date()
    if spec == "due":
        return due.date()
    if re.fullmatch(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]", spec):
        return date.fromisoformat(spec)
    hour, minute = int(at[:2]), int(at[3:])
    for offset in range(0, 800):
        day = start.date() + timedelta(days=offset)
        if datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST) <= start:
            continue
        kind, _, arg = spec.partition(":")
        if (kind == "next" or (kind == "next-weekday" and day.weekday() == int(arg))
                or (kind == "next-annual" and (day.month, day.day) == (int(arg[:2]), int(arg[3:])))
                or (kind == "next-month-day" and day.day == int(arg))):
            return day
    raise PlanRefused("date spec cannot be resolved")


def _delta_ok(expected, before, after):
    diff = after - before
    if isinstance(expected, int):
        return diff == expected
    m = re.fullmatch(r">=(-?[0-9]+)", str(expected))
    return bool(m) and diff >= int(m.group(1))


# --- executor -----------------------------------------------------------------------------------------------------
@dataclass
class Ports:
    stack: object     # provision(), arm(), stop() -> dict, teardown() -> dict
    user: object      # userclient.Driver
    oracle: object    # snapshot() -> dict (receipts.parse_snapshot shape)
    faults: object    # apply(kind, case_id, context) -> {"verified": bool, ...}, release(kind) -> {"verified": bool}
    token: object = None
    facts: object = None   # callable() -> {"updates": [...], "sent": [...]} bot-side facts (l2r_protocol.status); LIVE needs it


def provenance(ports):
    """'live' only for the exact reviewed runtime classes constructed by live.run_live (which alone holds the runtime
    token); anything else, including subclasses and fakes, is 'fake-transport'. Decided once, never from flags. The VM path
    is live only for the exact `vm.ports.VmPorts` classes that `vmhost.drive` marked with `vmhost.LIVE_TOKEN`, which it grants
    solely to a `vmhost.NativeOps` adapter (none exists in this repository)."""
    from . import live, userclient

    if type(ports).__name__ == "VmPorts":
        from . import vmhost
        from ..vm import channel, fault_ports, ports as vm_ports

        vm = (type(ports) is vm_ports.VmPorts and type(ports.faults) is fault_ports.VmFaults
              and type(ports.user) is userclient.Driver and type(ports.user.adapter) is vm_ports.ClientPort
              and type(ports.guest) is channel.GuestPort and ports.token is vmhost.LIVE_TOKEN)
        return "live" if vm else "fake-transport"
    exact = (type(ports.stack) is live.DockerStack and type(ports.oracle) is live.PsqlOracle
             and type(ports.faults) is live.DockerFaults and type(ports.user) is userclient.Driver
             and type(ports.user.adapter) is userclient.TelethonUserClient and ports.token is live.RUNTIME_TOKEN)
    return "live" if exact else "fake-transport"


class Executor:
    def __init__(self, manifest, ports, pins: Pins, *, tag, clock=time.time, monotonic=time.monotonic, sleep=time.sleep,
                 due_lead_s=360, binding=None, expected_dates=None, deadline=None):
        refuse(not re.fullmatch(r"L2[0-9a-f]{6}", tag), "run tag must be L2 + 6 hex")
        self.m, self.p, self.pins, self.tag = manifest, ports, pins, tag
        self.cases = {c["id"]: c for c in manifest["cases"]}
        self.clock, self.monotonic, self.sleep, self.due_lead_s = clock, monotonic, sleep, due_lead_s
        self.deadline = deadline if deadline is not None else float("inf")
        self.provenance = provenance(ports)
        self.domain_proven = False
        self.seen_proposals, self.evidence_ids = set(), set()
        self.ledger = []          # per-turn binding record: nonce, anchor id, processed update, receipt ids
        self.binding = dict(binding or {})   # candidate, manifest sha256, approval digest, run (level2_verdict checks)
        self.updates = None       # receipts.UpdateLedger of this run
        self.expected_dates = dict(expected_dates or {})   # spec -> ISO date from the PINNED fixture (lunar-first)
        self.results, self.cleanup = [], {}
        self.active_fault = None
        self.mapping = {}         # receipt id -> user-observed id, proven by correlate (never assumed equal)

    def label(self, state):
        return state if self.provenance == "live" else f"FAKE-{state}"

    def run(self, run_name):
        refuse(run_name not in self.m["runs"] or run_name == "offline", "unknown or non-live run")
        order = self.m["runs"][run_name]
        try:
            self.p.stack.provision()
            self.p.user.open()   # the starting high-water mark of this chat is read BEFORE the application is armed
            self.p.stack.arm()
            self.updates = receipts.UpdateLedger(receipts.parse_snapshot(self.p.oracle.snapshot())["cursor"])
            for cid in order:
                try:
                    result = self.case(self.cases[cid])
                finally:
                    self.p.user.case_deadline = self.p.user.run_deadline
                self.results.append(result)
                if result["state"] not in (self.label("PASS"), self.label("PLATFORM-NEGATIVE")) or result.get("stops_run"):
                    break
            # EVERY passing terminal verdict, terminal fault cases included, is preceded by a closing reconcile above the
            # high-water mark and a recheck of every evidence-bearing message.
            if self.results and all(r["state"] in (self.label("PASS"), self.label("PLATFORM-NEGATIVE"))
                                    for r in self.results):
                self.p.user.reconcile()
                self.p.user.verify_evidence(self.evidence_ids)
        except Blocked as exc:
            self.results.append({"id": "RUN", "state": "BLOCKED", "reason": str(exc)})
        except Inconclusive as exc:
            self.results.append({"id": "RUN", "state": "INCONCLUSIVE", "reason": str(exc)[:200]})
        except (tgt.TargetRefused, UncertainOutcome) as exc:
            self.results.append({"id": "RUN", "state": "STOPPED", "reason": str(exc)[:200]})
        finally:
            self.finish()
        done = {r["id"] for r in self.results}
        self.results += [{"id": cid, "state": "NOT RUN"} for cid in order if cid not in done]
        return self.summary(run_name)

    def finish(self):
        def owned():
            snap = receipts.parse_snapshot(self.p.oracle.snapshot())
            live_rules = [p for p in snap["proposal"] if p["state"] in ("active", "paused", "pending")]
            mine = self.tag.casefold()
            return {"owned": sum(mine in p["title"].casefold() for p in live_rules),
                    "foreign": sum(mine not in p["title"].casefold() for p in live_rules)}

        for name, action in (("rules", owned), ("stop", self.p.stack.stop), ("disconnect", self.p.user.disconnect),
                             ("teardown", self.p.stack.teardown)):
            try:
                value = action()
                self.cleanup[name] = value if value is not None else "done"
            except Exception as exc:  # cleanup failure is reported, never hidden, never retried automatically
                self.cleanup[name] = f"FAILED ({type(exc).__name__})"

    def clean(self):
        return cleanup_ok(self.cleanup)

    def summary(self, run_name):
        ok = {self.label(s) for s in ("PASS", "PLATFORM-NEGATIVE", "OFFLINE-NEGATIVE")} | {"OFFLINE-NEGATIVE"}
        complete = (all(r["state"] in ok for r in self.results) and self.clean()
                    and not any(r["id"] == "RUN" for r in self.results))
        return {"run": run_name, "provenance": self.provenance, "results": self.results, "cleanup": self.cleanup,
                "binding": self.binding, "case_order": list(self.m["runs"][run_name]),
                "updates": list(self.updates.claims) if self.updates else [], "turns": len(self.ledger), "domain_equality": "proven" if self.domain_proven else "unproven",
                "run_verdict": "COMPLETE" if complete else "INCOMPLETE"}

    RECOVERY_SLACK_S = 120

    def case_window_s(self, case):
        """The case's whole budget on the host monotonic clock: every turn timeout, declared wait, await timeout and
        recovery poll window it declares, the lease wait of a delivery fault (the slot becomes due `due_lead_s` after the
        case starts) and a fixed slack. No wait inside the case may outlive it."""
        total = float(self.RECOVERY_SLACK_S)
        turn_cost = case["limits"]["turn_timeout_s"]
        for step in case["steps"]:
            if step["action"] in ("send", "click"):
                total += turn_cost
            elif step["action"] == "wait":
                total += step["seconds"]
            elif step["action"] == "await":
                total += step["timeout_s"]
            elif step["action"] == "recover":
                total += self.RECOVERY_POLLS * self.RECOVERY_INTERVAL_S
        if case.get("fault", {}).get("kind") not in (None, "pause-application"):
            total += self.due_lead_s + 60
        if case.get("fault", {}).get("kind") == "pause-application":
            total += case["fault"].get("seconds", 0)
        return total

    def check_window(self, ctx, what):
        if self.monotonic() > ctx["deadline"]:
            raise Inconclusive(f"{what} outlived its case window")

    # -- one case ----------------------------------------------------------------------------------------------------
    def case(self, case):
        out = {"id": case["id"], "l1": case["l1"], "category": case["category"], "evidence": case["evidence"],
               "provenance": self.provenance, "steps": []}
        if case["evidence"] == "offline-negative-evidence":
            return out | {"state": "OFFLINE-NEGATIVE", "offline_tests": case["offline_tests"]}
        user, oracle = self.p.user, self.p.oracle
        before = receipts.parse_snapshot(oracle.snapshot())
        start = datetime.fromtimestamp(self.clock(), IST)
        due = (start + timedelta(seconds=self.due_lead_s)).replace(second=0, microsecond=0)
        ctx = {"captures": {}, "due": due, "start": start, "tomorrow": (start + timedelta(days=1)).date(), "platform": 0,
               "application": 0, "fault": None, "claims": [], "lease": None, "fault_outcome": None,
               "deadline": min(self.deadline, self.monotonic() + self.case_window_s(case)), "quarantine": None, "mark": None}
        self.active_fault = None
        user.begin_case(case["id"], CaseLimits(**case["limits"]), deadline=ctx["deadline"])
        try:
            for step in case["steps"]:
                self.check_window(ctx, "case step")
                out["steps"].append(self.step(case, step, ctx))
                self.check_window(ctx, "case step")
                if self.active_fault == "pause-application" and step["action"] == "send":
                    late = self.late_reply(ctx, out)
                    after = receipts.parse_snapshot(oracle.snapshot())
                    b, a = receipts.counts(before), receipts.counts(after)
                    failures = [k for k, v in case["db"].items() if k != "cursor" and not _delta_ok(v, b[k], a[k])]
                    if case["db"]["cursor"] != 1 or a["cursor"] != late["update"] + 1:
                        failures.append("cursor")
                    if failures:
                        late.update(state="FAIL", db_failures=failures)
                    self.check_window(ctx, "late reply")
                    return out | self.label_late(late)
            fault = self.fault_verdict(case, ctx)
        except Inconclusive as exc:
            return out | {"state": self.label("INCONCLUSIVE-FAULT" if "fault" in case else "INCONCLUSIVE"),
                          "reason": str(exc)[:200], "stops_run": True}
        except UncertainOutcome as exc:
            return out | {"state": self.label("UNCERTAIN"), "reason": str(exc)[:200], "stops_run": True}
        except DriverRefused as exc:
            return out | {"state": self.label("STOPPED"), "reason": str(exc)[:200], "stops_run": True}
        except (PlanRefused, BindingFailed) as exc:
            return out | {"state": self.label("FAIL"), "reason": str(exc)[:200], "stops_run": True}
        finally:
            if self.active_fault == "pause-application":  # never leave the application paused
                self.p.faults.release(self.active_fault)
                self.active_fault = None
        after = receipts.parse_snapshot(oracle.snapshot())
        b, a = receipts.counts(before), receipts.counts(after)
        # The manifest cursor counts every declared send/press; a press Telegram itself refused never reaches the bot.
        # It is checked against the exact processed-update LEDGER, never by subtracting cursors.
        expected = {k: v for k, v in case["db"].items() if k != "cursor"}
        failures = [k for k, v in expected.items() if not _delta_ok(v, b[k], a[k])]
        if len(ctx["claims"]) != case["db"]["cursor"] - ctx["platform"]:
            failures.append("updates")
        if a["cursor"] != (self.updates.last + 1 if self.updates.claims else b["cursor"]):
            failures.append("cursor")
        if "rule" in case:
            fragment = case["rule"]["title_contains"].replace("{tag}", self.tag).casefold()
            rows = sorted((p for p in after["proposal"] if fragment in p["title"].casefold() and p["state"] != "pending"),
                          key=lambda p: (p["revision"], p["request_id"]))
            want = {k: v for k, v in case["rule"].items() if k != "title_contains"}
            if not rows or any(rows[-1].get(k) != v for k, v in want.items()):
                failures.append("rule")
        if failures:
            return out | {"state": self.label("FAIL"), "db_failures": failures, "stops_run": True}
        if fault:
            out["fault"] = fault
        # the complete evidence set the aggregate demands, recorded only after every check above held
        out["proof"] = {"db_verified": True, "cursor_verified": True, "rule_verified": "rule" in case,
                           "turns_bound": sum(1 for st in out["steps"] if st.get("nonce")),
                           "correlated": bool(self.p.facts is not None)}
        if ctx["platform"] and not ctx["application"]:
            return out | {"state": self.label("PLATFORM-NEGATIVE"), "stops_run": bool(case.get("terminal"))}
        return out | {"state": self.label("PASS"), "stops_run": bool(case.get("terminal"))}

    def label_late(self, verdict):
        return verdict | {"state": self.label(verdict["state"])}

    # -- faults ------------------------------------------------------------------------------------------------------
    def apply_fault(self, case, ctx):
        kind = case["fault"]["kind"]
        rule = ctx["captures"][case["fault"]["rule"]]["proposal"] if "rule" in case["fault"] else None
        self.observation_point(ctx)      # snapshot, floor and instant BEFORE the triggering action
        started_wall = self.clock()
        # the lease wait is bounded by the case window on the ONE host monotonic clock the executor decides on
        result = self.p.faults.apply(kind, case["id"], {"rule": rule, "deadline": ctx["deadline"]})
        self.check_window(ctx, "the fault's lease wait")
        if not isinstance(result, dict) or result.get("verified") is not True:
            raise Inconclusive(f"fault {kind} did not take verified effect")
        lease = result.get("lease")
        if kind != "pause-application":
            if not isinstance(lease, dict) or not {"slot", "attempts", "attempt_rows", "operations"} <= set(lease):
                raise Inconclusive(f"fault {kind} was not bound to an exact delivery lease")
            ctx["lease"] = lease
        if kind == "kill-application":
            # unknown outcome: the observation window starts at the VERIFIED KILL, not at the start of the lease wait.
            # The chat floor and database mark stay pre-action (a delivery in the kill's own window is evidence), and
            # the kill instant must lie inside this call, within the declared skew bound.
            killed = result.get("kill_wall")
            if (type(killed) not in (int, float) or not math.isfinite(killed) or killed < started_wall - l2r_protocol.SKEW_S
                    or killed > self.clock() + l2r_protocol.SKEW_S):
                raise Inconclusive("the verified kill instant lies outside the fault call")
            mark, floor, _ = ctx["observe"]
            ctx["observe"] = (mark, floor, min(float(killed), self.clock()))
            ctx["kill_wall"] = float(killed)
        self.active_fault, ctx["fault"] = kind, {"kind": kind, "rule": rule}
        ctx["known_ops"] = {r["operation"] for r in ctx["observe"][0]["delivery_reservation"]}
        return {"action": "fault", "kind": kind, "label": "reviewed-fault-injection", "verified": True,
                "lease": ({"slot": lease["slot"], "attempts": lease["attempts"], "operations": lease["operations"]}
                          if lease else None)}

    RECOVERY_POLLS, RECOVERY_INTERVAL_S = 15, 20

    def observation_point(self, ctx):
        """Everything a later delivery could be attributed to is observed from a mark taken BEFORE the action that can
        cause it (fault, reconnect): the database snapshot, the chat floor and the instant."""
        ctx["observe"] = (receipts.parse_snapshot(self.p.oracle.snapshot()), self.p.user.correlator.high_water,
                          self.clock())

    def _poll_terminal(self, ctx, check):
        """Poll for the quarantined terminal state, bounded by the recovery window AND the case window (host monotonic)."""
        end = self.monotonic() + self.RECOVERY_POLLS * self.RECOVERY_INTERVAL_S
        while True:
            snap = receipts.parse_snapshot(self.p.oracle.snapshot())
            try:
                return check(snap), snap
            except Inconclusive:
                if self.monotonic() >= min(end, ctx["deadline"]):
                    raise
                self.sleep(min(self.RECOVERY_INTERVAL_S, min(end, ctx["deadline"]) - self.monotonic()))

    def recover(self, case, ctx):
        """Bind the fault's consequence to the exact lease BEFORE recovery, recover with a verified, grant-bound effect,
        then require the quarantined terminal state of that same lease. Both delivery faults end `uncertain`: the unknown
        outcome by reconciliation, the pre-send conservatively (OD-25); neither is ever claimed retryable or resent.
        Recovery that cannot be verified is INCONCLUSIVE-FAULT, never PASS."""
        refuse(ctx["fault"] is None or ctx["lease"] is None, "recover without an applied delivery fault")
        kind, rule, lease = ctx["fault"]["kind"], ctx["fault"]["rule"], ctx["lease"]
        snap = receipts.parse_snapshot(self.p.oracle.snapshot())
        if kind == "disconnect-egress":
            ctx["fault_outcome"] = receipts.fault_presend_outcome(snap, rule, lease, ctx.get("known_ops", ()))
        else:
            ctx["fault_outcome"] = receipts.fault_unknown_outcome(snap, rule, lease)
        self.observation_point(ctx)
        digest = self.binding.get("approval_digest")
        fault = dict(ctx["fault"], grant_sha256=digest if isinstance(digest, str) and l2r_protocol.HEX64.fullmatch(digest)
                     else None)
        prior_fingerprint = receipts.quarantine_fingerprint(snap, rule, lease)
        done = self.p.faults.recover(kind, fault)
        self.check_window(ctx, "recovery")
        if not isinstance(done, dict) or done.get("verified") is not True:
            raise Inconclusive(f"recovery from {kind} did not take verified effect (terminal state unproven)")
        if kind == "kill-application":
            proven, snap = self._poll_terminal(
                ctx, lambda sn: receipts.recovered_terminal(sn, rule, lease, ctx.get("observed_deliveries", 0)))
        else:
            proven, snap = self._poll_terminal(ctx, lambda sn: receipts.recovered_presend(sn, rule, lease))
        ctx["fault_outcome"] |= proven
        ctx["quarantine"] = receipts.quarantine_fingerprint(snap, rule, lease)
        refuse(ctx["quarantine"] != prior_fingerprint, "the faulted slot was re-attempted during recovery")
        return {"action": "recover", "kind": kind, "verified": True}

    def fault_verdict(self, case, ctx):
        if "fault" not in case or case["fault"]["kind"] == "pause-application":
            return None
        refuse(ctx["fault"] is None, "declared fault was never applied")
        refuse(ctx["fault_outcome"] is None or ctx["quarantine"] is None, "declared fault was never recovered and proven")
        # the post-recovery window is over: the slot must be the very quarantined one, with no resend through it
        window = receipts.no_resend_through_window(receipts.parse_snapshot(self.p.oracle.snapshot()),
                                                   ctx["fault"]["rule"], ctx["lease"], ctx["quarantine"])
        out = {"kind": ctx["fault"]["kind"], **ctx["fault_outcome"], **window,
               "post_recovery_deliveries": ctx.get("post_recovery_deliveries", 0)}
        if ctx["fault"]["kind"] == "kill-application":
            out["observed_deliveries"] = ctx.get("observed_deliveries", 0)
        return out

    def late_reply(self, ctx, out):
        """The turn must time out deterministically while the application is verifiably paused; after release exactly
        one late bot message arrives, is never attributed, and is the settled receipt of that same update."""
        user, last = self.p.user, out["steps"][-1]
        if last["turn_state"] != "uncertain" or last["observed"]:
            raise Inconclusive("a reply arrived before the pause took effect")
        released = self.p.faults.release(self.active_fault)
        self.active_fault = None
        if not isinstance(released, dict) or released.get("verified") is not True:
            raise Inconclusive("unpause did not take verified effect")
        late = user.drain_unattributed(min(60, ctx["deadline"] - self.monotonic()))
        now = receipts.parse_snapshot(self.p.oracle.snapshot())
        receipt = receipts.bind_message(ctx["late_mark"], now, self.pins.user_id)
        previous_update = self.updates.last
        self.updates.claim(receipt.update, ctx["late_mark"]["cursor"], now["cursor"], "late-reply")
        correlated = self.correlate_late(ctx, late, receipt, now, previous_update)
        ok = len(late) == 1 and late[0].id not in user.attributed and {late[0].id} == receipt.sent_ids
        self.evidence_ids |= {r.id for r in late} | set(receipt.sent_ids)    # rechecked for later edits or deletion
        return {"state": "PASS" if ok else "FAIL", "late_reply": len(late), "update": receipt.update,
                "fault": "pause-application", "stops_run": True,
                "proof": {"late_correlated": correlated, "db_verified": True, "cursor_verified": True}}

    def correlate_late(self, ctx, late, receipt, now, previous_update):
        """The closing fetch's late message is correlated with the ORIGINAL update: the user's sent message maps to the
        bot-side update, and the single late message maps one-to-one to that update's journal receipt."""
        if self.p.facts is None:
            if self.provenance == "live":
                raise Inconclusive("cross-API correlation facts are unavailable from the application guest")
            return False
        updates, sent_facts = self.bot_facts()
        user_id = self.pins.user_id
        self._verdict(correlate.map_send_to_update(
            ctx["late_sent"], updates, user_id=user_id, chat_id=user_id, cursor_before=ctx["late_mark"]["cursor"],
            cursor_after=now["cursor"], previous_update=previous_update, skew_s=l2r_protocol.SKEW_S,
            window_s=RUN_BOUNDS["reply_window_s"], quiet_complete=True))
        observed = [{"id": r.id, "text": r.text, "date": r.date} for r in late]
        facts = [f for f in sent_facts if f["message_id"] in receipt.sent_ids and f["method"] == "sendMessage"]
        mapped = self._verdict(correlate.map_receipts_to_observed(facts, observed, receipt.sent_ids,
                                                                  skew_s=l2r_protocol.SKEW_S, chat_id=user_id,
                                                                  after=ctx["late_sent"]["date"]))
        self._verdict(correlate.correlate_late_reply(observed, receipt.update, receipt.sent_ids, mapped))
        return True

    # -- steps -------------------------------------------------------------------------------------------------------
    def step(self, case, step, ctx):
        user, action = self.p.user, step["action"]
        if action == "fault":
            return self.apply_fault(case, ctx)
        if action == "recover":
            return self.recover(case, ctx)
        observed_from = ctx.pop("observe", None) if action in ("await", "wait") else None
        mark = observed_from[0] if observed_from else receipts.parse_snapshot(self.p.oracle.snapshot())
        pressed, answer, watch, row, data = None, None, (), None, None
        if action == "send":
            turn = user.send(render_text(step["text"], self.tag, ctx["due"]), step["expect"])
            ctx["late_sent"] = {"id": turn.sent_message_id, "text": render_text(step["text"], self.tag, ctx["due"]),
                                "date": turn.sent_at}
            if case.get("fault", {}).get("after") == "send":
                ctx["late_mark"] = mark
                self.apply_fault(case, ctx)
        elif action == "click":
            row, data, pressed = self.control(step, ctx)
            turn = user.click(row, data, step["expect"], mode=step.get("mode"))
            answer = user.records[turn.number].answer
            watch = (row.id,)
            if answer == "platform-refused":
                pressed = ("platform-refused",)
        elif action == "await":
            turn = user.await_unsolicited(step["expect"], window_s=step["timeout_s"],
                                          **({"floor": observed_from[1], "since": observed_from[2]} if observed_from else {}))
        else:  # wait: ONE observation turn that keeps watching for its WHOLE declared window
            turn = user.await_unsolicited("none", window_s=step["seconds"],
                                          **({"floor": observed_from[1], "since": observed_from[2]} if observed_from else {}))
        user.collect(turn, watch=watch, empty_ok=action == "wait", full_window=action == "wait")
        if step.get("expect") == "late":
            return {"action": action, "expect": "late", "turn_state": turn.state,
                    "observed": [r["message_id"] for r in turn.replies],
                    "edits": list(user.records[turn.number].edits)}
        now = receipts.parse_snapshot(self.p.oracle.snapshot())
        slot = path = None
        if action == "send":
            receipt = receipts.bind_message(mark, now, self.pins.user_id)
        elif action == "click":
            receipt = receipts.bind_callback(mark, now, self.pins.user_id, pressed)
        elif action == "await":
            rule = ctx["captures"][case["delivery"]["capture"]]["proposal"]
            receipt, slot, path = receipts.bind_delivery(mark, now, self.pins.user_id, rule)
            refuse(ctx["lease"] is not None, "a faulted slot is quarantined (OD-25); no later delivery of it is expected")
        else:
            receipt = self.wait_receipt(step, ctx, mark, now, turn)
        previous_update = self.updates.last
        if receipt.update is not None:
            self.updates.claim(receipt.update, mark["cursor"], now["cursor"], turn.number)
            ctx["claims"].append(receipt.update)
        if action == "send" and "{tag}" in step["text"]:
            refuse(any(self.tag.casefold() not in p["title"].casefold() for p in receipt.new_proposals),
                   "a durable proposal of this update does not carry this run's tag (inbound identity mismatch)")
        observed_ids = {r["message_id"] for r in turn.replies}
        proven_by_correlator = self.cross_check(ctx, step, action, turn, receipt, mark, now, previous_update, pressed,
                                                 row if action == "click" else None, data if action == "click" else None)
        if not proven_by_correlator:
            self.check_domain(observed_ids, receipt.sent_ids)
        state = user.close(turn, receipt.sent_ids, receipt.edit_ids)
        refuse(state != "closed", f"turn {state}: {turn.reason}")
        record = user.records[turn.number]
        observed = [self.classify_row(i) for i in sorted(observed_ids)]
        edited = [self.classify_row(i) for i in record.edits]
        self.ledger.append({"turn": turn.number, "nonce": turn.nonce, "anchor": turn.sent_message_id,
                            "update": receipt.update, "receipt_ids": sorted(receipt.sent_ids | receipt.edit_ids)})
        self.evidence_ids |= observed_ids | set(record.edits)
        result = {"action": action, "expect": step.get("expect", "none"), "turn_state": state, "observed": observed,
                  "edits": edited, "update": receipt.update, "nonce": turn.nonce}
        if action == "click":
            return self.click_result(step, ctx, result, record, receipt, answer, mark, now, pressed)
        if action == "await":
            refuse(observed != ["reminder"] or render_text(step["contains"], self.tag, ctx["due"])
                   not in user.attributed[slot["message"]][1].text, "reminder text differs")
            return result | {"slot": "bound", "receipt_path": path}
        if action == "wait":
            return result
        refuse(step["expect"] not in observed, f"expected {step['expect']}, observed {observed}")
        if "capture" in step:
            self.capture(step, ctx, turn, receipt, now)
            result["date_source"] = ctx.pop("date_source", None)
        return result

    def wait_receipt(self, step, ctx, mark, now, turn):
        related = {c["proposal"] for c in ctx["captures"].values() if c["proposal"]}
        receipt = receipts.bind_quiet(mark, now, self.pins.user_id, related)
        if step.get("deliveries", 0) == "0-or-1":   # unknown outcome: the killed worker may or may not have delivered
            refuse(len(turn.replies) > 1, "more than one delivery after an unknown outcome")
            ctx["observed_deliveries"] = len(turn.replies)
            if turn.replies:
                refuse(classify(turn.replies[0]["text"], (), self.m) != "reminder",
                       "the unknown-outcome delivery is not the reminder")
                if "contains" in step:    # bound to THIS rule's reminder text, never to the reminder format alone
                    refuse(render_text(step["contains"], self.tag, ctx["due"]) not in turn.replies[0]["text"],
                           "the delivery is not this captured rule's reminder")
            receipt.sent_ids = {r["message_id"] for r in turn.replies}
            return receipt
        refuse(turn.replies, "a bot message arrived during a declared quiet wait")
        if ctx.get("quarantine") is not None:      # the post-recovery window: zero deliveries, no resend
            ctx["post_recovery_deliveries"] = 0
        return receipt

    def bot_facts(self):
        """Validated bot-side facts (updates processed by the application, sends it made) from the app guest."""
        raw = self.p.facts()
        if not isinstance(raw, dict) or set(raw) - {"updates", "sent", "app", "worker", "cursor"}:
            raise Inconclusive("bot-side facts are malformed")
        try:
            return ([l2r_protocol.update_fact(u) for u in raw.get("updates", ())],
                    [l2r_protocol.sent_fact(x) for x in raw.get("sent", ())])
        except l2r_protocol.ProtocolError as exc:
            raise Inconclusive(f"bot-side facts failed validation: {exc}") from None

    @staticmethod
    def _verdict(v):
        if v.state == correlate.FAIL:
            raise BindingFailed(v.reason)
        if v.state == correlate.INCONCLUSIVE:
            raise Inconclusive(v.reason)
        return v

    def cross_check(self, ctx, step, action, turn, receipt, mark, now, previous_update, pressed, row, data):
        """Prove the cross-API ID mapping of this turn (correlate.py): the user's sent message or press <-> exactly one
        bot-side update; every journal receipt <-> exactly one user-observed message; the pressed callback token <-> its
        offer and bot-side message. Returns True when the mapping proved the id domains; without bot-side facts a live
        run is INCONCLUSIVE (the fake-transport path keeps the receipt-set comparison only)."""
        if self.p.facts is None:
            if self.provenance == "live":
                raise Inconclusive("cross-API correlation facts are unavailable from the application guest")
            return False
        if action == "click" and pressed and pressed[0] == "platform-refused":
            return False
        updates, sent_facts = self.bot_facts()
        user_id = self.pins.user_id
        window = RUN_BOUNDS["reply_window_s"]
        if action == "send":
            sent = {"id": turn.sent_message_id, "text": render_text(step["text"], self.tag, ctx["due"]), "date": turn.sent_at}
            inbound = self._verdict(correlate.map_send_to_update(
                sent, updates, user_id=user_id, chat_id=user_id, cursor_before=mark["cursor"], cursor_after=now["cursor"],
                previous_update=previous_update, skew_s=l2r_protocol.SKEW_S, window_s=window, quiet_complete=turn.state != "uncertain"))   # collect() completed its quiet period
            refuse(inbound.detail["update"] != receipt.update, "sent message and SQL receipt name different updates")
        elif action == "click":
            inbound = self._verdict(correlate.map_press_to_update(
                data, updates, user_id=user_id, chat_id=user_id, cursor_before=mark["cursor"], cursor_after=now["cursor"],
                previous_update=previous_update, update=receipt.update))
            origins = [bot_id for bot_id, observed_id in self.mapping.items() if observed_id == row.id]
            if origins != [inbound.detail["bot_message"]]:
                raise BindingFailed("callback update did not name the exact pressed message")
            if getattr(self.p, "strict_journal", False):
                receipts.check_callback_marker(mark, now, user_id, pressed, origins[0])
        proven = False
        if receipt.sent_ids:
            observed = [{"id": r["message_id"], "text": r["text"], "date": r["date"]} for r in turn.replies]
            facts = [f for f in sent_facts if f["message_id"] in receipt.sent_ids and f["method"] == "sendMessage"]
            verdict = self._verdict(correlate.map_receipts_to_observed(facts, observed, receipt.sent_ids,
                                                                       skew_s=l2r_protocol.SKEW_S,
                                                                       chat_id=user_id, after=turn.sent_at))
            self.mapping.update(verdict.detail["mapping"])
            if not verdict.detail["ids_equal"]:
                raise Inconclusive("bot-side and user-side message ids are not provably equal in this chat")
            self.domain_proven = proven = True
        if receipt.edit_ids:
            versions = self.p.user.ledger.versions
            edited = []
            for bot_id in receipt.edit_ids:
                row_id = self.mapping.get(bot_id)
                if row_id is None or row_id not in self.p.user.records[turn.number].edits:
                    raise BindingFailed("edit receipt did not name an observed version of a known message")
                text, edit_date = versions[row_id][-1]
                if not logic.finite_timestamp(edit_date):
                    raise BindingFailed("observed edit lacks a finite version timestamp")
                edited.append({"id": row_id, "text": text, "date": edit_date})
            facts = [f for f in sent_facts if f["message_id"] in receipt.edit_ids
                     and f["method"] == "editMessageText" and f["date"] >= turn.sent_at - l2r_protocol.SKEW_S]
            verdict = self._verdict(correlate.map_receipts_to_observed(
                facts, edited, receipt.edit_ids, skew_s=l2r_protocol.SKEW_S, chat_id=user_id, after=turn.sent_at))
            if any(self.mapping[bot_id] != row_id for bot_id, row_id in verdict.detail["mapping"].items()):
                raise BindingFailed("edit version belongs to another message")
        if action == "click" and step.get("mode") != "wrong-origin":
            rows = [{"id": r.id, "text": r.text, "date": r.date, "buttons": [list(b) for b in r.buttons]}
                    for _, r in self.p.user.attributed.values()]
            pressed_row = next(r for r in rows if r["id"] == row.id)
            self._verdict(correlate.map_token_to_message(data, pressed_row, rows, now, self.mapping))
        return proven

    def check_domain(self, observed, sent):
        """Bot-side receipt ids and user-side observed ids are compared as ONE domain only after the first turn proves
        it; an unequal first comparison makes the whole run INCONCLUSIVE (never a count-based fallback)."""
        if self.domain_proven or not observed or not sent:
            return
        if observed != sent:
            raise Inconclusive("bot-side and user-side message ids are not provably equal in this chat")
        self.domain_proven = True

    def click_result(self, step, ctx, result, record, receipt, answer, mark, now, pressed):
        expect = step["expect"]
        if expect == "answer-only":
            refuse(result["observed"] or record.edits, "duplicate/stale press produced a new message or edit")
            if pressed[0] == "platform-refused":
                ctx["platform"] += 1
                return result | {"answer_level": "platform-refused"}
            refuse(receipt.answers != 1, "duplicate/stale press has no settled callback answer receipt")
            refuse(not re.search(self.m["callback_answers"][step["answer"]], answer or ""), "callback answer differs")
            ctx["application"] += 1
            return result | {"answer_class": step["answer"], "answer_level": "application"}
        if expect == "refused-or-no-effect":
            refuse(result["observed"] or record.edits or receipt.edit_ids or receipt.sent_ids,
                   "wrong-origin press had a visible effect")
            before = receipts.index(mark, "proposal")
            refuse([p for p in now["proposal"] if before.get(str(p["id"]), {}).get("state") != p["state"]],
                   "wrong-origin press changed a proposal")
            if pressed[0] == "platform-refused":
                ctx["platform"] += 1
                return result | {"answer_level": "platform-refused"}
            ctx["application"] += 1
            return result | {"answer_level": "application"}
        refuse(pressed[0] == "platform-refused", "a required press was refused by Telegram")
        refuse(expect not in result["observed"] + result["edits"],
               f"expected {expect}, observed {result['observed'] + result['edits']}")
        if "capture" in step:
            self.capture(step, ctx, record.turn, receipt, now)
            result["date_source"] = ctx.pop("date_source", None)
        return result

    def classify_row(self, message_id):
        row = self.p.user.attributed.get(message_id, (None, None))[1]
        versions = self.p.user.ledger.versions.get(message_id) or [("", None)]
        buttons = row.buttons if row is not None and len(versions) == 1 else ()
        return classify(versions[-1][0], buttons, self.m)

    # -- captures and controls ---------------------------------------------------------------------------------------
    def capture(self, step, ctx, turn, receipt, now):
        rows = [self.p.user.attributed[r["message_id"]][1] for r in turn.replies]
        with_controls = [r for r in rows if r.buttons]
        refuse(len(with_controls) != 1, "exactly one bot message with controls must be captured")
        row = with_controls[0]
        kind = classify(row.text, row.buttons, self.m)
        refuse(kind != step["expect"], f"captured message is {kind}, not {step['expect']}")
        entry = {"row": row, "kind": kind, "proposal": None, "related": set(receipt.related), "offer": None}
        if kind == "preview":
            proposal = logic.exact_pair([d for _, d in row.buttons])
            self.bind_preview(step, ctx, row, proposal, receipt, now)
            entry["proposal"] = proposal
        elif kind == "conflict-preview":
            refuse(len(receipt.new_offers) != 1, "a conflict disclosure must be bound to exactly one new offer")
            offer = receipt.new_offers[0]
            refuse({CONFLICT_DATA.fullmatch(d).group(2) for _, d in row.buttons} != {str(offer["id"])},
                   "conflict controls name another offer")
            call = self.bind_preview(step, ctx, row, offer["proposal"], receipt, now, page=str(offer["id"]))
            refuse(offer["preview_call"] != call["id"], "the override offer is not bound to this proposal's preview call")
            entry["proposal"], entry["offer"] = offer["proposal"], str(offer["id"])
        ctx["captures"][step["capture"]] = entry

    def bind_preview(self, step, ctx, row, proposal, receipt, now, page=False):
        """Exact proposal-to-message binding: the proposal was created by THIS update, never seen earlier in the run, and
        its own `ui_call` row (the only one naming it) is the sendMessage receipt whose message IS the observed preview
        (conflict disclosures: one of its page ids). Date and time come from the declared spec, the database row and the
        text; a change preview (cancel, transition) is bound to its target instead of a date."""
        refuse(proposal is None or proposal in self.seen_proposals, "preview proposal missing or reused in this run")
        created = {p["id"]: p for p in receipt.new_proposals}
        refuse(proposal not in created or created[proposal]["request_id"] != receipt.update,
               "preview proposal was not created by this exact update")
        calls = [c for c in receipt.calls if c["proposal"] == proposal]
        refuse(len(calls) != 1 or calls[0]["method"] != "sendMessage" or calls[0]["chat"] != self.pins.user_id,
               "the proposal has no single sendMessage receipt in this turn")
        if not page:
            refuse(calls[0]["message"] != row.id, "the observed preview is not the receipt message of its proposal")
        else:    # `page` is the offer id: the page must be one of THAT offer's own disclosure delivery pages
            refuse(row.id not in receipt.pages.get(page, set()), "the observed disclosure page is not one of its offer's pages")
        self.seen_proposals.add(proposal)
        db = created[proposal]
        change = step.get("change")
        if change:
            changes = [c for c in now["ui_change"] if c["proposal"] == proposal]
            targets = set(receipt.related) - set(created)
            want = "cancel" if change == "cancel" else step["transition"]
            refuse(len(changes) != 1 or changes[0]["action"] != want or len(targets) != 1
                   or changes[0]["target"] not in targets, f"the {change} preview has no exact {want} change of its rule")
            if change == "cancel":
                refuse(db["title"].casefold() not in row.text.casefold(), "the cancel preview does not name its rule")
            return calls[0]
        at = f"{ctx['due']:%H:%M}" if step["at"] == "due" else step["at"]
        refuse(db["at_time"] != f"{at}:00", "preview proposal time differs from the request")
        spec = step["date"]
        if spec == "lunar-first":
            when = self.expected_dates.get(spec)     # from the PINNED fixture, never from the proposal under test
            if not isinstance(when, str) or not re.fullmatch(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]", when):
                raise Inconclusive("the expected lunar first-occurrence date is not available from the pinned fixture")
            refuse(db["starts"] != when, "preview proposal date differs from the pinned fixture's first occurrence")
            refuse(date.fromisoformat(when) <= ctx["start"].date(), "the pinned first occurrence is not in the future")
            ctx["date_source"] = "fixture-producer"
        else:
            ctx["date_source"] = "computed"
            when = expected_date(spec, ctx["start"], at, ctx["due"]).isoformat()
            refuse(db["starts"] != when, "preview proposal date differs from the request")
        refuse(not logic.check_exact_datetime(row.text, when, at), "preview text does not state the exact date/time")
        return calls[0]

    def control(self, step, ctx):
        entry, source = ctx["captures"][step["target"]], ctx["captures"][step.get("from", step["target"])]
        row, spec = entry["row"], step["control"]
        if spec in ("confirm", "cancel"):
            refuse(source["kind"] != "preview", "captured message has no exact pair")
            return (row, f"{spec}/{source['proposal']}",
                    ("proposal", source["proposal"], source["related"],
                     "none" if step.get("mode") == "wrong-origin" else "accept" if spec == "confirm" else "reject"))
        if spec == "conflict-approve":
            refuse(entry["kind"] != "conflict-preview", "conflict approval needs a captured conflict disclosure")
            hits = [d for label, d in row.buttons if label == "Save anyway"]
            refuse(len(hits) != 1, "conflict approval control is not unique")
            return row, hits[0], ("offer", entry["offer"])
        refuse(entry["kind"] not in ("rules-page", "paused-page"), "label controls need a rule page")
        fragment = step["match"].replace("{tag}", self.tag).casefold()
        if entry["kind"] == "paused-page":
            hits = [d for label, d in row.buttons if re.fullmatch(spec[6:], label) and fragment in label.casefold()]
        else:
            numbers = [m.group(1) for line in row.text.splitlines()
                       if fragment in line.casefold() and (m := re.match(r"\s*([1-9][0-9]*)[.)]", line))]
            refuse(len(numbers) != 1, "rule list does not identify exactly one owned rule")
            hits = [d for label, d in row.buttons if re.fullmatch(spec[6:], label)
                    and re.search(rf"(?<![0-9]){numbers[0]}$", label)]
        refuse(len(hits) != 1, "rule list control is not unique")
        kind = "rule-modify" if spec.startswith("label:^Modify") else "rule-title"
        return row, hits[0], (kind, fragment)


def cleanup_ok(c):
    """Cleanup evidence recomputed from the report itself (never from a verdict field)."""
    return (isinstance(c, dict) and all(not str(v).startswith("FAILED") for v in c.values())
            and isinstance(c.get("rules"), dict) and c["rules"].get("foreign") == 0
            and isinstance(c.get("stop"), dict) and c["stop"].get("postflight") == "resolved"
            and c["stop"].get("secrets") == "removed" and c["stop"].get("application") in ("exited", "stopped")
            and c.get("disconnect") not in (None, "") and isinstance(c.get("teardown"), dict)
            and c["teardown"].get("status") == "clean")


def _updates_ok(s, cases):
    """Positive processed-update ids, one per required send/press of each live case (a press Telegram itself refused
    carries none), and exactly the ids of the run's ledger."""
    seen = []
    for r in s.get("results", []):
        case = cases.get(r.get("id"))
        if case is None or case["evidence"] == "offline-negative-evidence":
            continue
        required = [st for st in case["steps"] if st["action"] in ("send", "click")]
        got = [st for st in r.get("steps", []) if st.get("action") in ("send", "click")]
        if len(got) != len(required):
            return False
        for want, st in zip(required, got):
            u = st.get("update")
            if u is None:
                # only a press the manifest declares refusable may lack an update, and only as a labelled platform refusal
                if not ((st.get("answer_level") == "platform-refused"
                         and want["action"] == "click" and want.get("expect") in ("answer-only", "refused-or-no-effect"))
                        or want.get("expect") == "late"):
                    return False
            elif type(u) is not int or u <= 0:
                return False
            else:
                seen.append(u)
        if "late_reply" in r:
            if type(r.get("update")) is not int or r["update"] <= 0:
                return False
            seen.append(r["update"])
    ledger = s.get("updates")
    return bool(seen) and isinstance(ledger, list) and seen == ledger


FAULT_EVIDENCE = {
    "disconnect-egress": {"terminal": "uncertain", "retryable": False, "no_delivery": True, "no_resend": True,
                          "window_closed_uncertain": True, "post_recovery_deliveries": 0},
    "kill-application": {"terminal": "uncertain", "no_resend": True, "window_closed_uncertain": True,
                         "post_recovery_deliveries": 0},
}


def _step_problems(cid, want, st, nonces, manifest):
    """Every reason one recorded step cannot support its manifest step (empty = complete)."""
    why = []
    if st.get("action") != want["action"]:
        return [f"{cid}: recorded action differs from the manifest step"]
    action, expect = want["action"], want.get("expect")
    if action in ("fault", "recover"):
        if st.get("verified") is not True:
            why.append(f"{cid}: {action} step has no verified effect")
        return why
    if expect == "late":
        if (st.get("turn_state") != "uncertain" or st.get("observed") != [] or st.get("edits") != []
                or st.get("answer_level") == "platform-refused"):
            why.append(f"{cid}: the late-reply turn did not time out deterministically before the pause took effect")
        return why
    if st.get("turn_state") != "closed":
        why.append(f"{cid}: {action} turn is not closed")
    nonce = st.get("nonce")
    if not isinstance(nonce, str) or len(nonce) < 16 or nonce in nonces:
        why.append(f"{cid}: turn nonce is missing or reused")
    else:
        nonces.add(nonce)
    observed, edits = st.get("observed"), st.get("edits")
    if not isinstance(observed, list) or not isinstance(edits, list):
        return why + [f"{cid}: observed message classes are not recorded"]
    if action == "wait":
        if observed and want.get("deliveries") != "0-or-1":
            why.append(f"{cid}: a declared quiet wait recorded a delivery")
        return why
    if action == "await":
        if observed != ["reminder"] or st.get("slot") != "bound" or st.get("receipt_path") != "journal":
            why.append(f"{cid}: the awaited reminder is not bound to its slot, attempt and journal delivery")
        return why
    if expect == "answer-only":
        if st.get("answer_level") != "application" or st.get("answer_class") != want.get("answer") or observed or edits:
            why.append(f"{cid}: the duplicate or stale press has no application-level answer")
    elif expect == "refused-or-no-effect":
        if st.get("answer_level") not in ("application", "platform-refused") or observed or edits:
            why.append(f"{cid}: the wrong-origin press is not recorded as having no effect")
    elif expect not in observed + edits:
        why.append(f"{cid}: expected {expect} was not observed")
    if st.get("answer_level") == "platform-refused":
        why.append(f"{cid}: a platform refusal never counts as live evidence")
    if want.get("date") == "lunar-first" and st.get("date_source") != "fixture-producer":
        why.append(f"{cid}: the lunar first occurrence is not bound to the independent fixture producer")
    return why


def _case_problems(r, case, nonces, manifest):
    """The COMPLETE evidence set a mandatory live case needs: every step, the oracle checks, the correlation and the
    case-specific proof (late reply, fault expectations). Missing evidence is a reason, never a default pass."""
    cid, why = case["id"], []
    steps = r.get("steps")
    if not isinstance(steps, list) or len(steps) != len(case["steps"]):
        return [f"{cid}: recorded steps differ from the manifest steps"]
    for want, st in zip(case["steps"], steps):
        why += _step_problems(cid, want, st, nonces, manifest)
    ev = r.get("proof")
    if not isinstance(ev, dict):
        return why + [f"{cid}: no proof block"]
    if case.get("fault", {}).get("kind") == "pause-application":
        if r.get("late_reply") != 1 or type(r.get("update")) is not int or r["update"] <= 0 or ev.get("late_correlated") is not True:
            why.append(f"{cid}: the late reply is not correlated with its original update by the closing fetch")
        return why
    if ev.get("db_verified") is not True or ev.get("cursor_verified") is not True:
        why.append(f"{cid}: oracle counts or cursor not verified")
    if ev.get("rule_verified") is not ("rule" in case):
        why.append(f"{cid}: the rule outcome is not verified")
    if ev.get("correlated") is not True:
        why.append(f"{cid}: cross-API ID mapping was not proven")
    if ev.get("turns_bound") != sum(1 for st in steps if st.get("nonce")):
        why.append(f"{cid}: turn bindings differ from the recorded turns")
    if "fault" in case:
        fault, want = r.get("fault"), FAULT_EVIDENCE[case["fault"]["kind"]]
        if not isinstance(fault, dict) or fault.get("kind") != case["fault"]["kind"] or any(
                fault.get(k) != v for k, v in want.items()):
            why.append(f"{cid}: fault expectations (quarantine, no resend through the post-recovery window) not proven")
        elif case["fault"]["kind"] == "disconnect-egress" and not (
                type(fault.get("reserved_attempts")) is int and fault["reserved_attempts"] >= 1
                and type(fault.get("attempts_after")) is int and fault["attempts_after"] >= 1):
            why.append(f"{cid}: the fault did not reach a reserved attempt")
        elif case["fault"]["kind"] == "kill-application":
            observed = sum(len(st.get("observed", [])) for want_step, st in zip(case["steps"], steps)
                           if want_step.get("deliveries") == "0-or-1" and isinstance(st.get("observed"), list))
            count = fault.get("observed_deliveries")
            if type(count) is not int or count not in (0, 1) or count != observed:
                why.append(f"{cid}: fault delivery count differs from the observation")
    return why


def _check_run(name, s, manifest, binding, digests):
    """Every reason one mandatory run summary cannot support a Level 2 verdict (empty list = valid)."""
    why, nonces = [], set()
    cases = {c["id"]: c for c in manifest["cases"]}
    want = list(manifest["runs"][name])
    got = [r.get("id") for r in s.get("results", [])]
    if got != want:
        why.append("case ids differ from the manifest run (missing, extra, reordered or RUN-level stop)")
    if s.get("case_order") != want:
        why.append("summary does not declare the manifest's case order")
    if s.get("provenance") != "live":
        why.append("provenance is not live")
    if s.get("run_verdict") != "COMPLETE":
        why.append("run verdict is not COMPLETE")
    for r in s.get("results", []):
        case = cases.get(r.get("id"))
        if case is None:
            continue
        if case["evidence"] != "offline-negative-evidence" and r.get("state") == "OFFLINE-NEGATIVE":
            why.append(f"{r['id']}: a live case is labelled offline")
        if r.get("state") not in ("PASS", "OFFLINE-NEGATIVE"):
            why.append(f"{r['id']}: outcome {r.get('state')} (a platform refusal is labelled and never live evidence)")
        elif case["evidence"] != "offline-negative-evidence":
            why += _case_problems(r, case, nonces, manifest)
        if (r.get("category"), r.get("evidence")) != (case["category"], case["evidence"]):
            why.append(f"{r['id']}: category or evidence differs from the manifest")
        if case["evidence"] == "offline-negative-evidence" and r.get("state") != "OFFLINE-NEGATIVE":
            why.append(f"{r['id']}: offline-only case is not labelled offline")
    if not cleanup_ok(s.get("cleanup")):
        why.append("cleanup evidence is not clean")
    b = s.get("binding") or {}
    expected = (binding.get("approval_digests") or {}).get(name)
    if (b.get("run") != name or b.get("candidate") != binding["candidate"]
            or b.get("manifest_sha256") != binding["manifest_sha256"]
            or not re.fullmatch(r"[0-9a-f]{64}", str(expected)) or b.get("approval_digest") != expected):
        why.append("candidate, manifest digest, run or approval digest binding differs")
    elif b["approval_digest"] in digests:
        why.append("approval digest reused by another run")
    else:
        digests.add(b["approval_digest"])
    updates = s.get("updates")
    if not isinstance(updates, list) or any(type(u) is not int for u in updates) or any(
            b2 != a2 + 1 for a2, b2 in zip(updates, updates[1:])):
        why.append("processed-update ledger is not an exact consecutive sequence")
    if not _updates_ok(s, cases):
        why.append("positive update ids do not match every required send and press of the cases (or the ledger)")
    return why


def level2_verdict(summaries, manifest, *, binding):
    """The ONLY Level 2 verdict. Every mandatory profile must be present once and valid against THIS manifest: exact case
    ids in order, only passing outcomes with matching category and evidence, live provenance, cleanup recomputed from its
    report, the candidate/manifest/run/approval-digest binding, and a consecutive processed-update ledger. Every required
    category except declared offline-only ones then needs an application-level PASS from a case of the manifest.
    A summary with zero cases, or category-only rows, can never pass."""
    refuse(not isinstance(binding, dict) or not environment.COMMIT.fullmatch(str(binding.get("candidate")))
           or not re.fullmatch(r"[0-9a-f]{64}", str(binding.get("manifest_sha256")))
           or set(binding.get("approval_digests") or ()) != set(MANDATORY_RUNS), "level2 binding malformed")
    approved_manifest, approved_digest = load_manifest()
    manifest_matches = manifest == approved_manifest and binding["manifest_sha256"] == approved_digest
    by_run = {}
    for s in summaries:
        refuse(s["run"] in by_run, "a run profile appears twice")
        by_run[s["run"]] = s
    missing_runs = [r for r in MANDATORY_RUNS if r not in by_run]
    digests, invalid = set(), {}
    for name in MANDATORY_RUNS:
        if name in by_run:
            why = _check_run(name, by_run[name], manifest, binding, digests)
            if why:
                invalid[name] = why
    cases = {c["id"]: c for c in manifest["cases"]}
    states = {}
    for name in MANDATORY_RUNS:
        for r in by_run.get(name, {}).get("results", []):
            case = cases.get(r.get("id"))
            if case is not None and case["evidence"] != "offline-negative-evidence":
                states.setdefault(case["category"], set()).add(r.get("state"))
    required = REQUIRED_CATEGORIES - OFFLINE_ONLY_CATEGORIES
    passed = {c for c, seen in states.items() if "PASS" in seen}
    platform_only = sorted(c for c, seen in states.items() if "PLATFORM-NEGATIVE" in seen and "PASS" not in seen)
    inconclusive = sorted(c for c, seen in states.items() if any(str(x).startswith("INCONCLUSIVE") for x in seen))
    missing = sorted(required - passed)
    covered = {cid for name in MANDATORY_RUNS for cid in manifest["runs"][name]}
    uncovered = sorted(c["id"] for c in manifest["cases"]
                       if c["evidence"] != "offline-negative-evidence" and c["id"] not in covered)
    ok = manifest_matches and not (missing_runs or invalid or missing or uncovered)
    return {"manifest_verified": manifest_matches, "level2": "PASS" if ok else "NOT-PASSED", "missing_runs": missing_runs, "invalid_runs": invalid,
            "uncovered_cases": uncovered,
            "offline_cases": sorted(c["id"] for c in manifest["cases"] if c["evidence"] == "offline-negative-evidence"),
            "not_live": sorted(r for r, s in by_run.items() if s.get("provenance") != "live"),
            "incomplete_runs": sorted(r for r, s in by_run.items() if s.get("run_verdict") != "COMPLETE"),
            "missing_categories": missing, "platform_only": platform_only, "inconclusive": inconclusive,
            "offline_only": sorted(OFFLINE_ONLY_CATEGORIES)}


def offline_status(repo=REPO):
    m, digest = load_manifest(repo)
    return {"manifest_sha256": digest, "cases": len(m["cases"]), "runs": {k: len(v) for k, v in m["runs"].items()},
            "level2": "NOT EXECUTED (no network authority under offline engineering)"}


def now_utc():
    return datetime.now(timezone.utc)


def authority(values, digest):
    return RunAuthority(digest, values["candidate"], values["window_start"], values["window_end"])
