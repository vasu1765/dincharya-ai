"""Level 2 dedicated Telegram end-to-end: manifest, plan template, digest gate and executor over injected ports.

Nothing here contacts a network by itself. The executor drives four ports: `stack` (fresh isolated synthetic DB, test
bot gateway/SDK, signed relay, application and worker), `user` (userclient.Driver over an adapter), `oracle`
(independent read-only SQL) and `faults` (reviewed infrastructure fault injection). Offline tests inject fakes; a fake
run is labelled `fake-transport` and can never yield a Level 2 pass (`level2_pass` requires every port to be live).
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from pathlib import Path
import time
from zoneinfo import ZoneInfo

from .. import environment
from .. import target as tgt
from . import logic
from .config import BOT_USERNAME
from .credentials import CREDENTIAL_DIR, DENY_PINS, MTPROTO_NAME, SESSION_NAME, TOKEN_NAME, Pins, RunAuthority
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
ACTIONS = ("send", "click", "await", "wait", "fault")
FAULTS = ("pause-application", "disconnect-egress", "kill-application")
COUNT_KEYS = ("proposals_total", "proposals_pending", "proposals_active", "proposals_paused", "proposals_cancelled",
              "proposals_expired", "lunar_rules_active", "occurrences_enabled", "slots_total", "slots_sent",
              "slots_sending", "slots_uncertain", "ui_send_received", "ui_edit_received", "ui_answer_received",
              "ui_unsettled", "journal_operations", "cursor")
# Independent read-only oracle (raw SQL over the synthetic DB; never the application's own helpers). Table/column names
# are taken from database/personal migrations; execution against PostgreSQL is NOT verified offline.
ORACLE_SQL = {
    "counts": "SELECT json_build_object("
              "'proposals_total',(SELECT count(*) FROM beta.proposal),"
              "'proposals_pending',(SELECT count(*) FROM beta.proposal WHERE state='pending'),"
              "'proposals_active',(SELECT count(*) FROM beta.proposal WHERE state='active'),"
              "'proposals_paused',(SELECT count(*) FROM beta.proposal WHERE state='paused'),"
              "'proposals_cancelled',(SELECT count(*) FROM beta.proposal WHERE state='cancelled'),"
              "'proposals_expired',(SELECT count(*) FROM beta.proposal WHERE state='expired'),"
              "'lunar_rules_active',(SELECT count(*) FROM beta.lunar_generic_rule r JOIN beta.proposal p ON p.id=r.proposal "
              "WHERE p.state='active'),"
              "'occurrences_enabled',(SELECT count(*) FROM beta.occurrence WHERE enabled),"
              "'slots_total',(SELECT count(*) FROM beta.slot),"
              "'slots_sent',(SELECT count(*) FROM beta.slot WHERE state='sent'),"
              "'slots_sending',(SELECT count(*) FROM beta.slot WHERE state='sending'),"
              "'slots_uncertain',(SELECT count(*) FROM beta.slot WHERE state='uncertain'),"
              "'ui_send_received',(SELECT count(*) FROM beta.ui_call WHERE method='sendMessage' AND state='received'),"
              "'ui_edit_received',(SELECT count(*) FROM beta.ui_call WHERE method='editMessageText' AND state='received'),"
              "'ui_answer_received',(SELECT count(*) FROM beta.ui_call WHERE method='answerCallbackQuery' AND state='received'),"
              "'ui_unsettled',(SELECT count(*) FROM beta.ui_call WHERE state IN ('reserved','uncertain')),"
              "'journal_operations',(SELECT count(*) FROM beta.journal_operation),"
              "'cursor',(SELECT coalesce(max(cursor_id),0) FROM beta.live_release))",
    "tagged_rule": "SELECT json_build_object('title',title,'state',state,'frequency',frequency,'at_time',at_time::text,"
                   "'offsets',offsets) FROM beta.proposal WHERE strpos(title,%(fragment)s)>0 AND state<>'pending' "
                   "ORDER BY revision DESC, request_id DESC",
    "owned_active": "SELECT title FROM beta.proposal WHERE state IN ('active','paused') ORDER BY request_id",
    "sent_slots_recipient": "SELECT count(*) FROM beta.slot WHERE state='sent' AND chat=%(user)s AND message>0",
}
TELEGRAM_CIDRS = ("149.154.160.0/20", "91.108.4.0/22", "91.108.8.0/22", "91.108.12.0/22", "91.108.16.0/22",
                  "91.108.20.0/22", "91.108.56.0/22", "91.105.192.0/23", "185.76.151.0/24")
NETWORK_ALLOWLIST = {
    "bot_api": {"host": "api.telegram.org", "port": 443, "tls": "hostname-verified", "process": "application only"},
    "mtproto": {"dcs": {"1": "149.154.175.53", "2": "149.154.167.51", "3": "149.154.175.100", "4": "149.154.167.91",
                        "5": "91.108.56.130"}, "port": 443, "process": "test-user client only"},
    "cidrs": list(TELEGRAM_CIDRS),
    "verification": "owner re-reads https://core.telegram.org/resources/cidr.txt in the network preflight; any "
                    "destination outside these ranges stops the run",
    "everything_else": "denied (no n8n personal workflow, no personal DB, no model provider, no package index)",
}
RUN_BOUNDS = {"messages": 40, "callbacks": 30, "max_cases": 24, "max_wait_s": 1000, "max_window_s": 7200,
              "quiet_s": 4, "reply_window_s": 60, "retrieval": {"max_rows": 12, "max_polls": 20, "deadline_s": 120,
                                                                 "poll_interval_s": 2}}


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


def load_manifest(repo=REPO, raw=None):
    raw = Path(repo, MANIFEST).read_bytes() if raw is None else raw
    m = json.loads(raw)
    refuse(m.get("mode") != PLAN_MODE or m.get("bot_username") != BOT_USERNAME, "manifest mode or bot differs")
    cases = {c["id"]: c for c in m["cases"]}
    refuse(len(cases) != len(m["cases"]) or len(cases) > RUN_BOUNDS["max_cases"], "duplicate or too many case ids")
    known = l1_case_ids(repo)
    receipts = set(m["receipt_classes"]) | set(logic.REPLY_CLASSES) | {"answer-only", "refused-or-no-effect", "late"}
    for case in m["cases"]:
        cid = case["id"]
        refuse(not re.fullmatch(r"L2-[A-Z0-9-]{3,40}", cid), f"{cid}: case id format")
        refuse(case["category"] not in CATEGORIES or case["evidence"] not in EVIDENCE, f"{cid}: category/evidence")
        refuse(not case["l1"] or not set(case["l1"]) <= known, f"{cid}: every case maps to existing L1 case ids")
        CaseLimits(**case["limits"])
        sends = sum(s["action"] == "send" for s in case["steps"])
        clicks = sum(s["action"] == "click" for s in case["steps"])
        refuse(sends > case["limits"]["messages"] or clicks > case["limits"]["callbacks"], f"{cid}: steps exceed limits")
        refuse(case["evidence"] == "offline-negative-evidence" and (case["steps"] or not case.get("offline_tests")),
               f"{cid}: offline negative evidence has no live steps and cites offline tests")
        refuse(case["evidence"] != "offline-negative-evidence" and not case["steps"], f"{cid}: live case without steps")
        refuse((case["evidence"] == "reviewed-fault-injection") != ("fault" in case), f"{cid}: fault label mismatch")
        if "fault" in case:
            refuse(case["fault"]["kind"] not in FAULTS, f"{cid}: unreviewed fault kind")
        captures = set()
        for step in case["steps"]:
            refuse(step["action"] not in ACTIONS, f"{cid}: unknown action")
            if step["action"] in ("send", "click", "await"):
                refuse(step["expect"] not in receipts, f"{cid}: unknown expectation {step['expect']}")
            if step["action"] == "click":
                refuse(step["target"] not in captures or step.get("from", step["target"]) not in captures,
                       f"{cid}: click target not captured earlier in the same case")
                refuse(step.get("mode") not in (None, "duplicate", "stale", "wrong-origin"), f"{cid}: click mode")
            if step["action"] == "wait":
                refuse(not 0 < step["seconds"] <= RUN_BOUNDS["max_wait_s"], f"{cid}: wait bound")
            if "capture" in step:
                captures.add(step["capture"])
        for key in case.get("db", {}):
            refuse(key not in COUNT_KEYS, f"{cid}: unknown oracle key {key}")
        refuse(case["evidence"] != "offline-negative-evidence" and "cursor" not in case["db"],
               f"{cid}: every live case asserts the exact inbound update count")
    listed = [cid for run in m["runs"].values() for cid in run]
    refuse(set(listed) != set(cases), "every case belongs to a run and every run case exists")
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


def _migrations(repo):
    """Reuse the reviewed, pinned migration chain (base, release, Gregorian, lunar windows) of the native plans."""
    try:
        plan = environment.build_plan(repo, mode=environment.LUNAR_MODE)
    except (tgt.TargetRefused, OSError, ValueError, KeyError) as exc:
        return [], f"migration chain unavailable offline ({type(exc).__name__})"
    steps = [{"id": s["id"], "stdin_file": s["stdin_file"], "stdin_sha256": s["stdin_sha256"]}
             for s in plan["steps"] if s["id"].startswith("migrate-")]
    return steps, plan.get("fixture_blocker")


def build_plan(repo=REPO):
    manifest, manifest_sha = load_manifest(repo)
    migrations, fixture_blocker = _migrations(repo)
    label = "org.dincharya.uat-telegram={NONCE}"
    prefix = "dincharya-uat-telegram-{NONCE}"
    stack = {
        "provision": [
            {"id": "daemon-check", "argv": ["docker", "info", "--format", "{{.ID}}"], "expect_stdout": environment.DAEMON_ID},
            *[{"id": f"image-check-{r}", "argv": ["docker", "image", "inspect", "--format", "{{.Id}}", i], "expect_stdout": i}
              for r, i in (("pg", tgt.PG_IMAGE), ("app", tgt.APP_IMAGE))],
            {"id": "inventory-before", "internal": "label-inventory-empty", "label": label},
            {"id": "network-private", "argv": ["docker", "network", "create", "--internal", "--label", label, f"{prefix}-private"]},
            {"id": "network-egress", "argv": ["docker", "network", "create", "--label", label, f"{prefix}-egress"]},
            {"id": "start-postgres", "argv": ["docker", "run", "-d", "--pull", "never", "--label", label, "--name", f"{prefix}-pg",
                                              "--network", f"{prefix}-private", "--network-alias", "db", "--read-only",
                                              "--tmpfs", "/var/lib/postgresql/data:rw,size=384m,nosuid,nodev",
                                              "--tmpfs", "/var/run/postgresql:rw,size=1m", "--tmpfs", "/tmp:rw,size=32m,noexec",
                                              "--security-opt", "no-new-privileges", "--memory", "512m", "--pids-limit", "128",
                                              "-e", "POSTGRES_HOST_AUTH_METHOD=scram-sha-256", "--env-file", "/dev/stdin",
                                              "-e", f"POSTGRES_DB={tgt.DB_NAME}", tgt.PG_IMAGE], "create": "pg",
             "stdin": "POSTGRES_PASSWORD=<fresh random, generated in memory, never logged>"},
            {"id": "wait-ready", "internal": "ready", "timeout_s": 60},
            {"id": "identity-check", "internal": "fresh-cluster-identity", "sql": environment.IDENTITY_SQL},
            *[{"id": s["id"], "internal": "migrate", "stdin_file": s["stdin_file"], "stdin_sha256": s["stdin_sha256"]}
              for s in migrations],
            {"id": "role-keys", "internal": "fresh-random-role-passwords", "roles": ["personal_gateway", "personal_worker"],
             "storage": "session tmpfs 0600, never logged"},
            {"id": "start-relay", "internal": "dedicated synthetic signed relay (tests/integration/beta_relay_journey.install)",
             "network": "private only"},
            {"id": "start-app", "argv": ["docker", "run", "-d", "--pull", "never", "--label", label, "--name", f"{prefix}-app",
                                         "--network", f"{prefix}-private", "--network-alias", "app", "--read-only",
                                         "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "{UID}:{GID}",
                                         "-v", "{ROOT}/source:/candidate:ro", "-v", "{ROOT}/session:/run/l2:ro",
                                         "-w", "/candidate", "-e", "PYTHONPATH=/candidate", "--entrypoint", "sleep",
                                         tgt.APP_IMAGE, "infinity"], "create": "app"},
            {"id": "connect-egress", "argv": ["docker", "network", "connect", f"{prefix}-egress", "{APP_CID}"],
             "note": "only the application joins the egress bridge; PG and relay stay internal"},
        ],
        "arm": [
            {"id": "synthetic-authority", "internal": "package-A reviewed authority/cutover path for recipient "
             f"{USER_ID_T} and bot {BOT_ID_T}", "blocked_until": "package A adopted planned-cutover profile"},
            {"id": "release-window", "argv": ["python3", "-B", "scripts/daily-release-config.py", "release", "--manifest",
                                              "{ROOT}/session/approval.json", "--revision", "{CANDIDATE}", "--host", "{HOST}"],
             "approval": {"owner": USER_ID_T, "bot": BOT_ID_T, "bot_username": BOT_USERNAME, "profile": "daily",
                          "start": START_T, "end": END_T, "commands": []}},
            {"id": "inject-bot-key", "internal": "credentials.read_bot_token -> {ROOT}/session/bot.key (0600 tmpfs)",
             "rule": "token read only inside the approved window; never argv/env/log; removed at stop"},
            {"id": "bot-preflight", "internal": "botapi.preflight", "methods": ["getMe", "getWebhookInfo", "getUpdates"]},
            {"id": "start-application", "argv": ["docker", "exec", "-d", "{APP_CID}", "python", "-B", "-m", "dincharya.daily_live",
                                                 "--authorized-root", "/run/l2", "--revision", "{CANDIDATE}", "--host", "{HOST}"]},
        ],
        "stop": [
            {"id": "stop-file", "internal": "touch {ROOT}/session/STOP"},
            {"id": "stop-application", "argv": ["docker", "stop", "-t", "5", "{APP_CID}"]},
            {"id": "remove-bot-key", "internal": "unlink {ROOT}/session/bot.key"},
            {"id": "bot-postflight", "internal": "botapi.postflight (no webhook, no polling consumer remains)"},
        ],
        "teardown": [
            {"id": "owned-cleanup", "internal": "label-scoped removal of the containers/networks created by THIS run only"},
            {"id": "inventory-after", "internal": "label-inventory-empty", "label": label},
        ],
    }
    plan = {
        "plan_version": 1, "mode": PLAN_MODE, "assignment": manifest["assignment"], "candidate": environment.CAND_T,
        "manifest": {"path": MANIFEST, "sha256": manifest_sha, "runs": manifest["runs"],
                     "cases": {c["id"]: {"l1": c["l1"], "evidence": c["evidence"], "limits": c["limits"]}
                               for c in manifest["cases"]}},
        "identities": {"bot_username": BOT_USERNAME, "bot_id": BOT_ID_T, "test_user_id": USER_ID_T,
                       "recipient_allowlist": [USER_ID_T], "deny_pins": "$HOME/" + str(DENY_PINS)},
        "window": {"start": START_T, "end": END_T, "max_s": RUN_BOUNDS["max_window_s"], "run": RUN_T},
        "network_allowlist": NETWORK_ALLOWLIST, "bounds": RUN_BOUNDS,
        "credentials": {"token": f"$HOME/{CREDENTIAL_DIR / TOKEN_NAME}", "mtproto": f"$HOME/{CREDENTIAL_DIR / MTPROTO_NAME}",
                        "session": f"$HOME/{CREDENTIAL_DIR / SESSION_NAME}", "directory_mode": "0700", "file_mode": "0600",
                        "rule": "stat-checked before use; read only inside the approved window; never in argv, env, "
                                "logs, reports, Git or review packets; reviewer has no credential access"},
        "isolation": {"database": f"fresh tmpfs PG17 {tgt.DB_NAME} on an internal bridge; no personal DB",
                      "n8n": "dedicated synthetic relay only; no personal n8n workflow",
                      "bot": "dedicated acceptance bot only; personal bot refused by username and deny pins",
                      "user": "dedicated non-personal test account session only; personal account refused by deny pins"},
        "oracle_sql": ORACLE_SQL, "stack": stack, "migration_count": len(migrations),
        "fault_injection": {"kinds": list(FAULTS), "label": "reviewed-fault-injection",
                            "rule": "applied only by the executor at the declared step; reported separately from real "
                                    "network observations; terminal faults end their run"},
        "cleanup": ["stop worker and application; no webhook or polling consumer remains (postflight)",
                    "owned synthetic schedules are destroyed with the disposable database; oracle lists them first",
                    "never delete chat history or messages; never contact any other user or chat",
                    "local private evidence retained; sanitized summary only"],
        "open_decisions": [],
    }
    if fixture_blocker:
        plan["lunar_fixture_blocker"] = fixture_blocker
    return plan


def template_digest(plan):
    return environment.plan_digest(plan)


def binding(plan, candidate, bot_id, user_id, window_start, window_end, run):
    refuse(not environment.COMMIT.fullmatch(str(candidate)), "candidate must be a 40-hex commit")
    refuse(any(type(v) is not int or v <= 0 for v in (bot_id, user_id, window_start, window_end)), "numeric bindings")
    refuse(bot_id == user_id, "bot and test user differ")
    refuse(not 0 < window_end - window_start <= RUN_BOUNDS["max_window_s"], "window out of bounds")
    refuse(run not in plan["manifest"]["runs"] or run == "offline", "unknown or non-live run")
    return {"template": template_digest(plan), "candidate": candidate, "bot_id": bot_id, "test_user_id": user_id,
            "window_start": window_start, "window_end": window_end, "run": run}


def approval_digest(plan, **values):
    return sha256(environment.canonical(binding(plan, **values)).encode("ascii"))


def gate(env, plan, now, **values):
    """Two-factor network gate: allow value AND exact approval digest; plus the window must be open now."""
    if env.get(ALLOW_ENV) != ALLOW_VALUE:
        return f"{ALLOW_ENV} must equal {ALLOW_VALUE}"
    try:
        wanted = approval_digest(plan, **values)
    except (PlanRefused, KeyError) as exc:
        return str(exc)
    if env.get(GATE_ENV) != wanted:
        return f"{GATE_ENV} must equal the approved digest for these exact bindings"
    if not values["window_start"] <= now < values["window_end"]:
        return "outside the approved window"
    return None


# --- executor -----------------------------------------------------------------------------------------------------
@dataclass
class Ports:
    stack: object     # provision(), arm(), stop(), teardown(), live
    user: object      # userclient.Driver
    oracle: object    # counts(), tagged_rule(fragment), owned_active(), sent_to(user_id), live
    faults: object    # apply(kind, case_id), release(kind), live
    live: bool = False


def classify(text, buttons, manifest):
    base = logic.classify_text(text, [d for _, d in buttons if d is not None] if buttons else ())
    if buttons and base == "malformed-controls" and any(d is None for _, d in buttons):
        return "malformed-controls"
    if base not in ("unclassified",):
        return base
    for name, pattern in manifest["receipt_classes"].items():
        if re.search(pattern, text or ""):
            return name
    return "unclassified"


def render_text(text, tag, due):
    out = text.replace("{tag}", tag).replace("{due_date}", f"{due:%Y-%m-%d}").replace("{due_time}", f"{due:%H:%M}")
    refuse("{" in out or "}" in out, "unrendered placeholder in a case text")
    return out


def _delta_ok(expected, before, after):
    diff = after - before
    if isinstance(expected, int):
        return diff == expected
    m = re.fullmatch(r">=(-?[0-9]+)", str(expected))
    return bool(m) and diff >= int(m.group(1))


class Executor:
    def __init__(self, manifest, ports, pins: Pins, *, tag, clock=time.time, monotonic=time.monotonic, sleep=time.sleep,
                 due_lead_s=360):
        refuse(not re.fullmatch(r"L2[0-9a-f]{6}", tag), "run tag must be L2 + 6 hex")
        self.m, self.p, self.pins, self.tag = manifest, ports, pins, tag
        self.cases = {c["id"]: c for c in manifest["cases"]}
        self.clock, self.monotonic, self.sleep, self.due_lead_s = clock, monotonic, sleep, due_lead_s
        self.active_fault = None
        self.results, self.cleanup = [], {}

    def evidence_label(self, case):
        if case["evidence"] == "offline-negative-evidence":
            return "offline-negative-evidence"
        live = self.p.live and all(getattr(port, "live", False) for port in (self.p.stack, self.p.oracle))
        live = live and getattr(self.p.user.adapter, "live", False)
        return case["evidence"] if live else "fake-transport"

    def run(self, run_name):
        refuse(run_name not in self.m["runs"] or run_name == "offline", "unknown or non-live run")
        order, stopped = self.m["runs"][run_name], None
        try:
            self.p.stack.provision()
            self.p.stack.arm()
            self.p.user.open()
            for cid in order:
                if stopped:
                    self.results.append({"id": cid, "state": "NOT RUN", "reason": stopped})
                    continue
                result = self.case(self.cases[cid])
                self.results.append(result)
                if result["state"] not in ("PASS", "FAKE-PASS") or result.get("stops_run"):
                    stopped = f"stopped after {cid}: {result.get('reason', result['state'])}"
        except Blocked as exc:
            self.results.append({"id": "RUN", "state": "BLOCKED", "reason": str(exc)})
        except (tgt.TargetRefused, UncertainOutcome) as exc:
            self.results.append({"id": "RUN", "state": "STOPPED", "reason": str(exc)[:200]})
        finally:
            self.finish()
        done = {r["id"] for r in self.results}
        self.results += [{"id": cid, "state": "NOT RUN", "reason": "run ended"} for cid in order if cid not in done]
        return self.summary(run_name)

    def finish(self):
        for name, action in (("owned_active", lambda: self.p.oracle.owned_active()), ("stop", self.p.stack.stop),
                             ("disconnect", self.p.user.disconnect), ("teardown", self.p.stack.teardown)):
            try:
                value = action()
                self.cleanup[name] = value if value is not None else "done"
            except Exception as exc:  # cleanup failure is reported, never hidden, never retried automatically
                self.cleanup[name] = f"FAILED ({type(exc).__name__})"
        foreign = [t for t in self.cleanup.get("owned_active") or [] if isinstance(t, str) and self.tag not in t]
        if foreign:
            self.cleanup["foreign_rules"] = len(foreign)

    def summary(self, run_name):
        live_cases = [r for r in self.results if r.get("evidence") in ("live-telegram", "reviewed-fault-injection")]
        clean = all(not str(v).startswith("FAILED") for v in self.cleanup.values()) and "foreign_rules" not in self.cleanup
        ok = bool(live_cases) and all(r["state"] == "PASS" for r in self.results if r["id"] != "RUN") and clean
        return {"run": run_name, "results": self.results, "cleanup": self.cleanup,
                "evidence": "live" if live_cases else "fake-transport (not Level 2 evidence)",
                "level2_pass": ok and not any(r["id"] == "RUN" for r in self.results)}

    # -- one case ----------------------------------------------------------------------------------------------------
    def case(self, case):
        label = self.evidence_label(case)
        out = {"id": case["id"], "l1": case["l1"], "evidence": label, "steps": []}
        if label == "offline-negative-evidence":
            return out | {"state": "OFFLINE-NEGATIVE", "offline_tests": case["offline_tests"]}
        user, oracle = self.p.user, self.p.oracle
        before = oracle.counts()
        refuse(set(before) != set(COUNT_KEYS), "oracle returned an unexpected key set")
        user.begin_case(case["id"], CaseLimits(**case["limits"]))
        due = (datetime.fromtimestamp(self.clock(), IST) + timedelta(seconds=self.due_lead_s)).replace(second=0, microsecond=0)
        captures, self.active_fault, self.refused = {}, None, 0
        try:
            for step in case["steps"]:
                out["steps"].append(self.step(case, step, captures, due))
            if self.active_fault == "pause-application":
                self.p.faults.release(self.active_fault)
                self.active_fault = None
                return self.late_reply_verdict(case, out, before, user.drain_unattributed(60))
        except UncertainOutcome as exc:
            return out | {"state": "UNCERTAIN", "reason": str(exc), "stops_run": True, "db_after": oracle.counts()}
        except DriverRefused as exc:
            return out | {"state": "STOPPED", "reason": str(exc)[:200], "stops_run": True}
        except PlanRefused as exc:
            return out | {"state": "FAIL", "reason": str(exc)[:200], "stops_run": True}
        finally:
            if self.active_fault == "pause-application":  # never leave the application paused
                self.p.faults.release(self.active_fault)
                self.active_fault = None
        after = oracle.counts()
        # The manifest cursor counts every declared send/press; a press Telegram itself refused never reaches the bot.
        expected = {k: (v - self.refused if k == "cursor" and isinstance(v, int) else v) for k, v in case["db"].items()}
        failures = [k for k, v in expected.items() if not _delta_ok(v, before[k], after[k])]
        if "rule" in case:
            rule = oracle.tagged_rule(case["rule"]["title_contains"].replace("{tag}", self.tag))
            want = {k: v for k, v in case["rule"].items() if k != "title_contains"}
            if not isinstance(rule, dict) or any(rule.get(k) != v for k, v in want.items()):
                failures.append("rule")
        if "delivery" in case and oracle.sent_to(self.pins.user_id) != case["delivery"]["slots_sent_to_test_user"]:
            failures.append("delivery-recipient")
        if case.get("terminal"):
            out["fault"] = case["fault"]["kind"]
        state = "FAIL" if failures else ("PASS" if label != "fake-transport" else "FAKE-PASS")
        return out | {"state": state, "db_failures": failures, "stops_run": bool(case.get("terminal"))}

    def late_reply_verdict(self, case, out, before, late):
        """Pass only if the turn timed out deterministically, exactly one late bot message then arrived, it was never
        attributed to any turn, and the oracle shows exactly the declared settled effects for that update."""
        after = self.p.oracle.counts()
        ok = (out["steps"] and out["steps"][-1].get("turn_state") == "uncertain" and len(late) == 1
              and all(r.id not in self.p.user.attributed for r in late)
              and all(_delta_ok(v, before[k], after[k]) for k, v in case["db"].items()))
        state = ("PASS" if self.evidence_label(case) != "fake-transport" else "FAKE-PASS") if ok else "FAIL"
        return out | {"state": state, "late_reply": len(late), "fault": case["fault"]["kind"], "stops_run": True}

    def step(self, case, step, captures, due):
        user, oracle, action = self.p.user, self.p.oracle, step["action"]
        if action == "wait":
            end = self.monotonic() + step["seconds"]
            while self.monotonic() < end:
                user.guard()
                self.sleep(min(5, max(0, end - self.monotonic())))
            turn = user.await_unsolicited("none")
            mark = oracle.counts()
            user.collect(turn, timeout_s=6, empty_ok=True)
            now = oracle.counts()
            state = user.close(turn, sum(now[k] - mark[k] for k in ("ui_send_received", "slots_sent")), 0)
            refuse(turn.replies, "a bot message arrived during a declared quiet wait")
            return {"action": "wait", "seconds": step["seconds"], "turn_state": state}
        if action == "fault":
            self.p.faults.apply(case["fault"]["kind"], case["id"])
            self.active_fault = case["fault"]["kind"]
            return {"action": "fault", "kind": case["fault"]["kind"], "label": "reviewed-fault-injection"}
        mark = oracle.counts()
        watch, answer = (), None
        if action == "send":
            turn = user.send(render_text(step["text"], self.tag, due), step["expect"])
            if case.get("fault", {}).get("after") == "send":
                self.p.faults.apply(case["fault"]["kind"], case["id"])
                self.active_fault = case["fault"]["kind"]
        elif action == "click":
            row, data = self.control(step, captures)
            turn = user.click(row, data, step["expect"], mode=step.get("mode"))
            answer = user.records[turn.number].answer
            watch = (row.id,)
        else:  # await: consecutive declared retrieval windows until the delivery timeout
            turn = user.await_unsolicited(step["expect"], window_s=step["timeout_s"])
        if action == "await":
            end = self.monotonic() + step["timeout_s"]
            while not turn.replies and self.monotonic() < end:
                user.collect(turn, timeout_s=min(user.retrieval.deadline_s, max(1, end - self.monotonic())), empty_ok=True)
            if not turn.replies:
                user.correlator.mark_uncertain(turn.number, "deterministic timeout: reminder not delivered")
        else:
            user.collect(turn, timeout_s=step.get("timeout_s"), watch=watch)
        now = oracle.counts()
        sent = now["ui_send_received"] - mark["ui_send_received"]
        if action == "await":  # a reminder is settled by the worker's sent slot, not by a UI reply
            sent += now["slots_sent"] - mark["slots_sent"]
        edits = now["ui_edit_received"] - mark["ui_edit_received"]
        state = user.close(turn, sent, edits)
        record = user.records[turn.number]
        observed = [classify(r["text"], self._buttons(r), self.m) for r in turn.replies]
        edited = [self._latest_class(i) for i in record.edits]
        result = {"action": action, "expect": step["expect"], "turn_state": state, "observed": observed,
                  "edits": edited, "settled": {"send": sent, "edit": edits}, "nonce": turn.nonce}
        if step["expect"] == "late":
            refuse(state != "uncertain" or turn.replies, "late-reply case received a timely reply")
            return result
        refuse(state != "closed", f"turn {state}: {turn.reason}")
        if step["expect"] == "answer-only":
            refuse(turn.replies or record.edits, "duplicate/stale press produced a new message or edit")
            if answer == "platform-refused":  # Telegram refused the data: the update never reached the application
                refuse(now["cursor"] != mark["cursor"], "platform-refused press still advanced the update cursor")
                self.refused += 1
                return result | {"answer_level": "platform-refused"}
            refuse(not re.search(self.m["callback_answers"][step["answer"]], answer or ""), "callback answer differs")
            return result | {"answer_class": step["answer"], "answer_level": "application"}
        if step["expect"] == "refused-or-no-effect":
            if answer == "platform-refused":
                refuse(now["cursor"] != mark["cursor"], "platform-refused press still advanced the update cursor")
                self.refused += 1
            refuse(turn.replies or record.edits or now["proposals_active"] != mark["proposals_active"],
                   "wrong-origin press had an effect")
            return result
        if step["expect"] == "reminder":
            refuse(len(turn.replies) != 1 or observed != ["reminder"]
                   or render_text(step["contains"], self.tag, due) not in turn.replies[0]["text"], "reminder not delivered exactly once")
            refuse(now["slots_sent"] - mark["slots_sent"] != 1, "delivered reminder has no sent-slot receipt")
            return result
        refuse(step["expect"] not in observed + edited, f"expected {step['expect']}, observed {observed + edited}")
        if "capture" in step:
            row = self.capture_row(turn, step)
            captures[step["capture"]] = row
        return result

    @staticmethod
    def _buttons(row):
        return tuple(("", d) for d in row["buttons"])

    def _latest_class(self, message_id):
        versions = self.p.user.ledger.versions.get(message_id) or [("", None)]
        return classify(versions[-1][0], (), self.m)

    def capture_row(self, turn, step):
        rows = [self.p.user.attributed[r["message_id"]][1] for r in turn.replies]
        with_controls = [r for r in rows if r.buttons]
        refuse(len(with_controls) != 1, "exactly one bot message with controls must be captured")
        row = with_controls[0]
        if step["expect"] in ("preview", "conflict-preview"):
            refuse(logic.exact_pair([d for _, d in row.buttons]) is None, "preview controls are not an exact Confirm/Cancel pair")
            if "datetime" in step:
                refuse(not logic.check_exact_datetime(row.text, *step["datetime"]), "preview date/time differs")
        return row

    def control(self, step, captures):
        row, source = captures[step["target"]], captures[step.get("from", step["target"])]
        spec = step["control"]
        if spec in ("confirm", "cancel"):
            proposal = logic.exact_pair([d for _, d in source.buttons])
            refuse(proposal is None, "captured message has no exact pair")
            return row, f"{spec}/{proposal}"
        refuse(not spec.startswith("label:") or "match" not in step, "unknown control spec")
        fragment = step["match"].replace("{tag}", self.tag)
        numbers = [m.group(1) for line in row.text.splitlines()
                   if fragment in line and (m := re.match(r"\s*([1-9][0-9]*)[.)]", line))]
        refuse(len(numbers) != 1, "rule list does not identify exactly one owned rule")
        hits = [d for label, d in row.buttons if d is not None and re.fullmatch(spec[6:], label)
                and re.search(rf"(?<![0-9]){numbers[0]}$", label)]
        refuse(len(hits) != 1, "rule list control is not unique")
        return row, hits[0]


def offline_status(repo=REPO):
    m, digest = load_manifest(repo)
    return {"manifest_sha256": digest, "cases": len(m["cases"]), "runs": {k: len(v) for k, v in m["runs"].items()},
            "level2": "NOT EXECUTED (no network authority under offline engineering)"}


def now_utc():
    return datetime.now(timezone.utc)


def authority(values, digest):
    return RunAuthority(digest, values["candidate"], values["window_start"], values["window_end"])
