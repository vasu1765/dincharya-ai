"""Typed command schema and result validation for the Level 2 VM guests (pure data; no transport, no I/O).

The orchestrator (host) sends one request per call over the VM channel (`GuestPort.call(role, command, args, deadline)`,
owned by the VM package). This module owns only WHAT may be asked and WHAT a result must look like:

* app guest    : `status`, `snapshot-sql`, `arm-fault`, `kill-worker`, `recover`, `clock`, `teardown`
* client guest : `send`, `press`, `fetch`, `clock`, `teardown`

Every result is validated before the oracle may use it: exact keys (unknown or missing keys are refused), exact types
(`bool` is never an `int`), bounded sizes, finite numbers, and no credential-shaped text anywhere. Guests hold no
oracle logic and the host never trusts a result that failed validation (`ProtocolError`, fail-closed).

Clocks. Every deadline and wait is decided on ONE host monotonic clock; a request carries `timeout_s` (a duration the
host computed from its own deadline), never a guest or wall instant. Guest `clock` replies and Telegram dates are
evidence only and are compared under a declared skew bound (`SKEW_S`).
"""
import math
import re

VERSION = 1
SKEW_S = 5.0                     # declared bound between guest/Telegram dates and the host clock
MAX_TIMEOUT_S = 1000.0
MAX_TEXT = 500
MAX_ROWS = 201
MAX_UPDATES = 200
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
HEX64 = re.compile(r"[0-9a-f]{64}")
ID32 = re.compile(r"[0-9a-f]{32}")
SECRET_SHAPES = (re.compile(r"[0-9]{6,}:[A-Za-z0-9_-]{30,}"),            # bot token
                 re.compile(r"(?i)\bapi[_-]?hash\b\s*[:=]\s*[0-9a-f]{20,}"),
                 re.compile(r"(?i)\b(?:auth[_-]?key|session[_-]?string|password)\b\s*[:=]"))
APP_COMMANDS = ("status", "snapshot-sql", "arm-fault", "kill-worker", "recover", "clock", "teardown", "cluster", "probe")
CLIENT_COMMANDS = ("identity", "send", "press", "fetch", "clock", "teardown", "probe")
COMMANDS = {"app": APP_COMMANDS, "client": CLIENT_COMMANDS}
FAULT_KINDS = ("pause-application", "disconnect-egress", "kill-application")
TEARDOWN_ITEMS = ("processes", "credential_files", "temporary_storage", "session_persistence", "persistent_copies",
                  "core_dumps")
TEARDOWN_STATES = ("removed", "uncertain")
MAX_SCANNED = 10_000_000
# Guest-link denial names the host ROLE probe needs (identical to `supervisor.DENIALS` and `probe._DENY`).
PROBE_DENIALS = ("off-pin", "cross-role", "host", "lan", "dns", "ipv6", "docker", "dbus", "interop", "proxy",
                 "abstract-unix")
PROBE_STATES = ("denied", "unproven")
SYSTEM_ID = re.compile(r"[1-9][0-9]{0,19}")
SNAPSHOT_STATEMENTS = ("snapshot", "routes")     # fixed, pinned statements; a request never carries SQL text


class ProtocolError(ValueError):
    """A request or guest result outside the typed schema (never partially accepted)."""


def refuse(condition, message):
    if condition:
        raise ProtocolError(message)


def _int(value, name, *, low=None, high=None):
    refuse(type(value) is not int or (low is not None and value < low) or (high is not None and value > high),
           f"{name} is not an integer in range")
    return value


def _finite(value, name):
    refuse(type(value) not in (int, float) or not math.isfinite(value), f"{name} is not a finite number")
    return float(value)


def _text(value, name, *, limit=MAX_TEXT, allow_empty=True):
    refuse(not isinstance(value, str) or len(value) > limit or (not allow_empty and not value), f"{name} is not text")
    refuse(any(p.search(value) for p in SECRET_SHAPES), f"{name} carries credential-shaped text")
    return value


def _keys(obj, required, optional=(), name="object"):
    refuse(not isinstance(obj, dict), f"{name} is not an object")
    refuse(set(required) - set(obj) or set(obj) - set(required) - set(optional), f"{name} has unexpected or missing keys")
    return obj


def _bool(value, name):
    refuse(type(value) is not bool, f"{name} is not a boolean")
    return value


# --- requests -----------------------------------------------------------------------------------------------------------
def _args_none(args):
    _keys(args, ())


def _args_snapshot(args):
    _keys(args, ("statement",))
    refuse(args["statement"] not in SNAPSHOT_STATEMENTS, "snapshot-sql names only a pinned statement")


def _args_arm(args):
    _keys(args, ("kind",), ("rule", "chat"))
    refuse("chat" in args and (args["kind"] != "kill-application" or type(args["chat"]) is not int
                               or not 0 < args["chat"] < 2**52), "arm-fault: chat belongs to the kill-application arm only")
    refuse(args["kind"] not in FAULT_KINDS, "arm-fault: unreviewed or wrong kind")
    if args["kind"] != "pause-application":
        refuse(not isinstance(args.get("rule"), str) or not UUID.fullmatch(args["rule"]), "arm-fault needs the rule id")
    else:
        refuse("rule" in args, "pause-application takes no rule")


def _args_kill(args):
    _keys(args, ("rule",), ("witness_id",))
    if "witness_id" in args:
        refuse(not isinstance(args["witness_id"], str) or not ID32.fullmatch(args["witness_id"]), "invalid witness id")
    refuse(not isinstance(args["rule"], str) or not UUID.fullmatch(args["rule"]), "kill-worker needs the rule id")


def _args_recover(args):
    _keys(args, ("kind", "grant_sha256"), ("rule",))
    refuse(args["kind"] not in FAULT_KINDS, "recover: unreviewed fault kind")
    refuse(not isinstance(args["grant_sha256"], str) or not HEX64.fullmatch(args["grant_sha256"]),
           "recover is bound to the owner's grant digest")
    if args["kind"] != "pause-application":
        refuse(not isinstance(args.get("rule"), str) or not UUID.fullmatch(args["rule"]), "recover needs the rule id")


def _args_send(args):
    _keys(args, ("text",))
    _text(args["text"], "text", allow_empty=False)
    refuse("\n" in args["text"], "a message is one line")


def _args_press(args):
    _keys(args, ("message_id", "data"))
    _int(args["message_id"], "message_id", low=1)
    _text(args["data"], "callback data", limit=64, allow_empty=False)


def _args_fetch(args):
    _keys(args, ("limit",), ("min_id", "ids"))
    _int(args["limit"], "limit", low=1, high=MAX_ROWS)
    refuse(("min_id" in args) == ("ids" in args), "fetch is by min_id XOR by ids")
    if "min_id" in args:
        _int(args["min_id"], "min_id", low=0)
    else:
        refuse(not isinstance(args["ids"], list) or not 0 < len(args["ids"]) <= MAX_ROWS, "ids out of bounds")
        for i in args["ids"]:
            _int(i, "id", low=1)


ARGS = {("app", "cluster"): _args_none, ("app", "probe"): _args_none, ("client", "probe"): _args_none,
        ("app", "status"): _args_none, ("app", "snapshot-sql"): _args_snapshot, ("app", "arm-fault"): _args_arm,
        ("app", "kill-worker"): _args_kill, ("app", "recover"): _args_recover, ("app", "clock"): _args_none,
        ("client", "identity"): _args_none, ("client", "send"): _args_send, ("client", "press"): _args_press, ("client", "fetch"): _args_fetch,
        ("client", "clock"): _args_none, ("app", "teardown"): _args_none, ("client", "teardown"): _args_none}


def request(role, command, args, *, timeout_s, call=1):
    """A validated request object. `timeout_s` is a duration derived from the host's monotonic deadline."""
    refuse(role not in COMMANDS or command not in COMMANDS[role], "command is not part of this guest's schema")
    refuse(type(timeout_s) not in (int, float) or not math.isfinite(timeout_s) or not 0 < timeout_s <= MAX_TIMEOUT_S,
           "timeout_s must be a finite duration in (0, 1000]")
    _int(call, "call", low=1)
    ARGS[(role, command)](args)
    return {"v": VERSION, "role": role, "command": command, "args": dict(args), "timeout_s": float(timeout_s), "call": call}


def validate_request(obj):
    _keys(obj, ("v", "role", "command", "args", "timeout_s", "call"), name="request")
    refuse(obj["v"] != VERSION, "unsupported protocol version")
    return request(obj["role"], obj["command"], obj["args"], timeout_s=obj["timeout_s"], call=obj["call"])


# --- facts --------------------------------------------------------------------------------------------------------------
def row_fact(row):
    """A user-observed Telegram row exactly as the client agent returns it (raw facts only)."""
    _keys(row, ("id", "out", "sender_id", "chat_id", "date", "text", "buttons", "edit_date", "reply_to", "media"), name="row")
    _int(row["id"], "row id", low=1)
    _bool(row["out"], "out")
    _int(row["sender_id"], "sender_id")
    _int(row["chat_id"], "chat_id")
    _finite(row["date"], "date")
    _text(row["text"], "row text", limit=4096)
    refuse(not isinstance(row["buttons"], list) or len(row["buttons"]) > 100, "buttons malformed")
    for b in row["buttons"]:
        refuse(not isinstance(b, list) or len(b) != 2 or not isinstance(b[0], str) or not (b[1] is None or isinstance(b[1], str)),
               "a button is [label, data-or-null]")
        _text(b[0], "button label", limit=200)
        if b[1] is not None:
            _text(b[1], "button data", limit=64)
    if row["edit_date"] is not None:
        _finite(row["edit_date"], "edit_date")
    if row["reply_to"] is not None:
        _int(row["reply_to"], "reply_to", low=1)
    _bool(row["media"], "media")
    return row


def update_fact(fact):
    """One inbound update as the application's poller processed it (supplied by the app guest `status`)."""
    _keys(fact, ("update_id", "kind", "from_id", "chat_id", "message_id", "text", "date", "data"), name="update")
    _int(fact["update_id"], "update_id", low=1)
    refuse(fact["kind"] not in ("message", "callback"), "update kind")
    _int(fact["from_id"], "from_id")
    _int(fact["chat_id"], "chat_id")
    _int(fact["message_id"], "message_id", low=1)
    _text(fact["text"], "update text")
    _finite(fact["date"], "update date")
    refuse((fact["kind"] == "callback") != isinstance(fact["data"], str), "callback data only on callbacks")
    if fact["data"] is not None:
        _text(fact["data"], "callback data", limit=64)
    return fact


def sent_fact(fact):
    """One bot-side send (a journal receipt's counterpart): id in the bot's receipt domain, text digest, date."""
    _keys(fact, ("message_id", "chat_id", "text_sha256", "date", "method"), name="sent fact")
    _int(fact["message_id"], "message_id", low=1)
    _int(fact["chat_id"], "chat_id")
    refuse(not isinstance(fact["text_sha256"], str) or not HEX64.fullmatch(fact["text_sha256"]), "text digest")
    _finite(fact["date"], "sent date")
    refuse(fact["method"] not in ("sendMessage", "editMessageText"), "sent method")
    return fact


def lease_fact(lease):
    _keys(lease, ("slot", "attempts", "state", "attempt_rows", "attempt_tokens", "operations", "reservations"),
          ("reservation_ops",), name="lease")
    _int(lease["slot"], "slot", low=1)
    _int(lease["attempts"], "attempts", low=0)
    refuse(not isinstance(lease["state"], str), "lease state")
    _int(lease["attempt_rows"], "attempt_rows", low=0)
    _int(lease["reservations"], "reservations", low=0)
    for name in ("attempt_tokens", "operations", "reservation_ops"):
        if name in lease:
            refuse(not isinstance(lease[name], list) or not all(isinstance(x, str) and UUID.fullmatch(x) for x in lease[name]),
                   f"lease {name} malformed")
    return lease


# --- results ------------------------------------------------------------------------------------------------------------
def _handoff(row):
    _keys(row, ("database", "rule", "slot", "attempt", "operation", "worker_pid", "worker_start_ticks",
                "lease_token", "witness_id", "transport_handoff", "settlement_barrier_held", "durable_settlement"),
          name="handoff")
    refuse(not isinstance(row["database"], str) or not re.fullmatch(r"[1-9][0-9]{0,19}", row["database"]),
           "invalid database system identifier")
    for field in ("rule", "operation", "lease_token"):
        refuse(not isinstance(row[field], str) or not UUID.fullmatch(row[field]), "invalid handoff identity")
    for field in ("slot", "attempt", "worker_pid", "worker_start_ticks"):
        _int(row[field], field, low=1)
    refuse(not isinstance(row["witness_id"], str) or not ID32.fullmatch(row["witness_id"]), "invalid witness id")
    for field in ("transport_handoff", "settlement_barrier_held", "durable_settlement"):
        _bool(row[field], field)


def _res_status(res):
    _keys(res, ("app", "worker", "cursor", "updates", "sent"), ("handoff",), name="status")
    if res.get("handoff") is not None:
        _handoff(res["handoff"])
    refuse(res["app"] not in ("running", "paused", "killed", "stopped"), "app state")
    refuse(res["worker"] not in ("running", "killed", "stopped"), "worker state")
    _int(res["cursor"], "cursor", low=0)
    refuse(not isinstance(res["updates"], list) or len(res["updates"]) > MAX_UPDATES, "updates malformed")
    refuse(not isinstance(res["sent"], list) or len(res["sent"]) > MAX_UPDATES, "sent facts malformed")
    for u in res["updates"]:
        update_fact(u)
    for s in res["sent"]:
        sent_fact(s)
    ids = [u["update_id"] for u in res["updates"]]
    refuse(ids != sorted(set(ids)), "update facts must be strictly increasing")


def _res_snapshot(res):
    _keys(res, ("statement", "value"), name="snapshot-sql")
    refuse(res["statement"] not in SNAPSHOT_STATEMENTS, "snapshot statement")
    refuse(not isinstance(res["value"], dict), "snapshot value")
    if res["statement"] == "snapshot":
        from . import receipts       # the one shape authority of the oracle; no SQL, no I/O

        try:
            receipts.parse_snapshot(res["value"])
        except receipts.BindingFailed as exc:
            raise ProtocolError(f"snapshot shape: {exc}") from None
    else:
        _keys(res["value"], ("conflict_router", "gregorian"), name="routes")
        _bool(res["value"]["conflict_router"], "conflict_router")
        _bool(res["value"]["gregorian"], "gregorian")


def _res_arm(res):
    _keys(res, ("verified", "lease", "armed_mono"), ("note",), name="arm-fault")
    _bool(res["verified"], "verified")
    if res["lease"] is not None:
        lease_fact(res["lease"])
    _finite(res["armed_mono"], "armed_mono")      # guest monotonic reading: evidence only
    if "note" in res:
        _text(res["note"], "note", limit=200)


WITNESS_KINDS = ("attempt-reserved", "send-begin", "transport-ack", "barrier-held", "kill-issued", "process-gone",
                 "settlement-commit", "barrier-released")


def witness_event(event):
    """One event of the guest-side settlement-barrier witness (L2R seam: an external transport wrapper plus a process
    controller, never product code). `seq` is the witness's own strictly increasing counter."""
    _keys(event, ("seq", "kind", "operation", "attempt", "lease_token", "pid", "start_ticks", "wall"), name="witness event")
    _int(event["seq"], "witness seq", low=1)
    refuse(event["kind"] not in WITNESS_KINDS, "witness event kind")
    for field in ("operation", "lease_token"):
        refuse(not isinstance(event[field], str) or not UUID.fullmatch(event[field]), "witness identity")
    _int(event["attempt"], "witness attempt", low=1)
    _int(event["pid"], "witness pid", low=0)
    _int(event["start_ticks"], "witness start ticks", low=0)
    _finite(event["wall"], "witness wall")
    return event


def cluster_fact(cluster):
    """Identity of the ONE disposable PostgreSQL cluster: system identifier plus the postmaster's own identity, so a
    restarted or recreated cluster differs even if a name is reused."""
    _keys(cluster, ("system_id", "postmaster_pid", "postmaster_start_ticks"), name="cluster")
    refuse(not isinstance(cluster["system_id"], str) or not re.fullmatch(r"[1-9][0-9]{0,19}", cluster["system_id"]),
           "invalid database system identifier")
    _int(cluster["postmaster_pid"], "postmaster pid", low=1)
    _int(cluster["postmaster_start_ticks"], "postmaster start ticks", low=1)
    return cluster


def kill_witness(witness):
    _keys(witness, ("events", "cluster"), name="kill witness")
    refuse(not isinstance(witness["events"], list) or not 0 < len(witness["events"]) <= 16, "witness events malformed")
    for event in witness["events"]:
        witness_event(event)
    cluster_fact(witness["cluster"])


def _res_kill(res):
    _keys(res, ("verified", "lease", "killed_wall", "worker_state"),
          ("note", "handoff", "exact_process_gone", "database_alive", "durable_settlement", "witness"), name="kill-worker")
    if "witness" in res:
        kill_witness(res["witness"])
    if "handoff" in res:
        _handoff(res["handoff"])
    for field in ("exact_process_gone", "database_alive", "durable_settlement"):
        if field in res:
            _bool(res[field], field)
    _bool(res["verified"], "verified")
    refuse(res["lease"] is None and res["verified"], "a verified kill is bound to the exact leased slot")
    if res["lease"] is not None:
        lease_fact(res["lease"])
    _finite(res["killed_wall"], "killed_wall")    # guest wall instant of the verified kill: evidence, skew-bounded
    refuse(res["worker_state"] not in ("killed", "running", "stopped"), "worker state")
    if "note" in res:
        _text(res["note"], "note", limit=200)


def _res_recover(res):
    _keys(res, ("verified", "grant_sha256"), ("note", "handoff", "quarantined", "worker_fenced", "cluster"), name="recover")
    if "cluster" in res:
        cluster_fact(res["cluster"])
    if "handoff" in res:
        _handoff(res["handoff"])
    for field in ("quarantined", "worker_fenced"):
        if field in res:
            _bool(res[field], field)
    _bool(res["verified"], "verified")
    refuse(not isinstance(res["grant_sha256"], str) or not HEX64.fullmatch(res["grant_sha256"]), "grant digest echo")
    if "note" in res:
        _text(res["note"], "note", limit=200)


def _res_clock(res):
    _keys(res, ("wall", "mono"), name="clock")
    _finite(res["wall"], "wall")
    _finite(res["mono"], "mono")


def _res_identity(res):
    _keys(res, ("user_id", "bot_id", "bot_username"), name="identity")
    _int(res["user_id"], "user id", low=1)
    _int(res["bot_id"], "bot id", low=1)
    refuse(res["user_id"] == res["bot_id"], "guest identity roles overlap")
    _text(res["bot_username"], "bot username", limit=32, allow_empty=False)


def _res_send(res):
    _keys(res, ("message_id", "date"), name="send")
    _int(res["message_id"], "message_id", low=1)
    _finite(res["date"], "date")


def _res_press(res):
    _keys(res, ("answer", "platform_refused"), name="press")
    refuse(res["answer"] is not None and not isinstance(res["answer"], str), "answer")
    if res["answer"] is not None:
        _text(res["answer"], "answer", limit=300)
    _bool(res["platform_refused"], "platform_refused")
    refuse(res["platform_refused"] and res["answer"] is not None, "a refused press has no answer")


def _res_fetch(res):
    _keys(res, ("rows",), name="fetch")
    refuse(not isinstance(res["rows"], list) or len(res["rows"]) > MAX_ROWS, "rows malformed")
    seen = set()
    for r in res["rows"]:
        if r is None:                      # a requested id that no longer exists (by-ids fetch); never silently dropped
            continue
        row_fact(r)
        refuse(r["id"] in seen, "fetch repeated a row")
        seen.add(r["id"])


def _res_teardown(role):
    """G-1 witness: credential-free teardown evidence. `removed` needs positive evidence (`scanned` >= 1)."""
    def check(res):
        _keys(res, ("role", "stopped", "items"), name="teardown")
        refuse(res["role"] != role, "teardown names another role")
        _bool(res["stopped"], "stopped")
        _keys(res["items"], TEARDOWN_ITEMS, name="teardown items")
        for name in TEARDOWN_ITEMS:
            item = _keys(res["items"][name], ("state", "scanned"), name=f"teardown {name}")
            refuse(item["state"] not in TEARDOWN_STATES, f"teardown {name} state")
            _int(item["scanned"], f"teardown {name} scanned", low=0, high=MAX_SCANNED)
            refuse(item["state"] == "removed" and item["scanned"] < 1, f"teardown {name} removed without evidence")
    return check


def _res_cluster(res):
    _keys(res, ("system_identifier",), name="cluster")
    refuse(not isinstance(res["system_identifier"], str) or not SYSTEM_ID.fullmatch(res["system_identifier"]),
           "invalid database system identifier")


def _res_probe(res):
    """Credential-free guest probe: a denial is `denied` only with positive evidence of a refused attempt."""
    _keys(res, ("booted", "credentials_absent", "denials"), name="probe")
    _bool(res["booted"], "booted")
    _bool(res["credentials_absent"], "credentials_absent")
    _keys(res["denials"], PROBE_DENIALS, name="probe denials")
    for name in PROBE_DENIALS:
        refuse(res["denials"][name] not in PROBE_STATES, f"probe denial {name} state")


RESULTS = {("app", "cluster"): _res_cluster, ("app", "probe"): _res_probe, ("client", "probe"): _res_probe,
           ("app", "teardown"): _res_teardown("app"), ("client", "teardown"): _res_teardown("client"),
           ("app", "status"): _res_status, ("app", "snapshot-sql"): _res_snapshot, ("app", "arm-fault"): _res_arm,
           ("app", "kill-worker"): _res_kill, ("app", "recover"): _res_recover, ("app", "clock"): _res_clock,
           ("client", "identity"): _res_identity, ("client", "send"): _res_send, ("client", "press"): _res_press, ("client", "fetch"): _res_fetch,
           ("client", "clock"): _res_clock}


def validate_result(role, command, result):
    """Return the result unchanged if (and only if) it is exactly the typed shape of that command."""
    refuse(role not in COMMANDS or command not in COMMANDS[role], "result for a command outside the schema")
    RESULTS[(role, command)](result)
    return result


# --- response envelope ---------------------------------------------------------------------------------------------------
ERROR_CODES = ("refused", "uncertain", "timeout", "schema", "unavailable")


def response_ok(call, result):
    return {"v": VERSION, "call": call, "ok": True, "result": result}


def response_error(call, code):
    """Fixed error code only: exception text may carry session or credential material and is never forwarded."""
    refuse(code not in ERROR_CODES, "unknown error code")
    return {"v": VERSION, "call": call, "ok": False, "error": code}


def validate_response(role, command, call, resp):
    """The host-side gate: the envelope answers THIS call and carries a typed result or one fixed error code."""
    _keys(resp, ("v", "call", "ok"), ("result", "error"), name="response")
    refuse(resp["v"] != VERSION or resp["call"] != call, "response does not answer this call")
    if resp["ok"] is True:
        refuse("error" in resp or "result" not in resp, "ok response carries a result only")
        return validate_result(role, command, resp["result"])
    refuse(resp["ok"] is not False or "result" in resp or resp.get("error") not in ERROR_CODES,
           "error response carries one fixed code only")
    raise GuestError(resp["error"])


class GuestError(Exception):
    """The guest answered with one fixed error code (never exception text)."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class GuestOutcome(GuestError):
    """Authenticated operation outcome. Framing and schema failures are separate."""


class ChannelValidator:
    def validate_request(self, role, command, args):
        refuse((role, command) not in ARGS, "command is outside the guest schema")
        ARGS[role, command](args)

    def validate_result(self, role, command, result):
        if isinstance(result, dict) and set(result) == {"error"}:
            code = result["error"]
            if code in ("uncertain", "timeout", "refused"):
                raise GuestOutcome(code)
            raise ProtocolError("invalid guest outcome")
        result = validate_result(role, command, result)
        if command in ("kill-worker", "recover") and result["verified"]:
            required = (("handoff", "exact_process_gone", "database_alive", "durable_settlement")
                        if command == "kill-worker" else ("handoff", "quarantined", "worker_fenced"))
            refuse(any(field not in result for field in required), "verified worker witness is incomplete")
        return result
