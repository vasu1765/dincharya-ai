"""Bot-side preflight, owner-approved /start drain and postflight (NETWORK STEPS: never executed offline).

These run INSIDE the application container (`docker exec <app> python -B -m tools.uat.isolated.telegram.botapi ...`),
so every Bot API request is confined by the verified `app` egress boundary; the host never opens a Bot API
connection. The container step prints a fixed-shape report with no token, URL or Telegram description text; the host
evaluates it against the numeric pins, deny list and grant (`evaluate_*`). The token appears only in the HTTPS request
URL built inside `BotApi.call`; diagnostics are fixed codes (`credentials.fixed_error`).

Consumer exclusivity is RESOLVED only when all hold: (1) the owner's grant attests a token rotation within seven days
and exclusive consumer custody after it; (2) getWebhookInfo shows no webhook and zero pending updates (after an
explicitly granted /start drain, if any); (3) three consecutive 25-second non-consuming long-poll probes each return
an empty result. HTTP 409, any transport error, or any returned update makes exclusivity UNRESOLVED and refuses the run.
"""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
import time

from .config import BOT_USERNAME
from .credentials import (CredentialRefused, Pins, TOKEN_SIZE, _ascii, fixed_error, install_log_redaction, open_private,
                          parse_bot_token)

API_ORIGIN = "https://api.telegram.org"
METHODS = ("getMe", "getWebhookInfo", "getUpdates")
TIMEOUT_S, PROBE_S, PROBES = 4, 25, 3
SHORT_CALLS_MAX = 6          # getMe, getWebhookInfo, up to two drain getUpdates, getWebhookInfo again, slack
PREFLIGHT_BUDGET_S = PROBES * (PROBE_S + 5) + SHORT_CALLS_MAX * TIMEOUT_S + 36   # = 150: the step's full timeout


class BotApiRefused(CredentialRefused):
    """Bot identity, webhook, pending-update or consumer state is not the approved dedicated state."""


class BotApiUnavailable(Exception):
    """Network/HTTP failure. The message is a fixed code."""


def refuse(condition, message):
    if condition:
        raise BotApiRefused(message)


@dataclass
class BotApi:
    post: object            # callable(url, body, timeout) -> (status:int, body:dict)
    token: object           # credentials.BotCredential
    calls: list = None

    def __post_init__(self):
        self.calls = []

    def call(self, method, body=None, timeout=TIMEOUT_S):
        refuse(method not in METHODS, f"method {method} is outside the preflight allowlist")
        self.calls.append(method)
        try:
            status, reply = self.post(f"{API_ORIGIN}/bot{self.token.value.reveal()}/{method}", dict(body or {}), timeout)
        except Exception as exc:  # network adapters put the URL (and so the token) in exception text
            raise BotApiUnavailable(fixed_error(method, exc)) from None
        if status == 409:
            raise BotApiRefused(f"{method}: http-409 another consumer is active")
        if status != 200 or not isinstance(reply, dict) or reply.get("ok") is not True:
            raise BotApiUnavailable(f"{method}: http-{status if type(status) is int else 'invalid'}")
        return reply.get("result")


def _probe(api):
    try:
        batch = api.call("getUpdates", {"limit": 1, "timeout": PROBE_S}, timeout=PROBE_S + 5)
    except BotApiRefused:
        return "conflict"
    except BotApiUnavailable:
        return "error"
    return "empty" if batch == [] else "updates"


def _me(api):
    me = api.call("getMe")
    if not isinstance(me, dict):
        return {"id": None, "is_bot": None, "username": None}
    return {"id": me.get("id") if type(me.get("id")) is int else None, "is_bot": me.get("is_bot") is True,
            "username": me.get("username") if isinstance(me.get("username"), str) else None}


def _webhook(api):
    hook = api.call("getWebhookInfo")
    hook = hook if isinstance(hook, dict) else {}
    pending = hook.get("pending_update_count")
    return {"url_empty": hook.get("url") == "", "pending": pending if type(pending) is int else -1}


def drain_start(api, user_id):
    """Owner-granted only: consume ONLY pending updates that are exactly `/start` from the test user's private chat.
    Anything else is left untouched and refuses the run. Returns the number of drained updates."""
    batch = api.call("getUpdates", {"limit": 3, "timeout": 0})
    refuse(not isinstance(batch, list) or len(batch) > 2, "pending updates are not a bounded /start set")
    last = None
    for update in batch:
        message = update.get("message") if isinstance(update, dict) else None
        refuse(not isinstance(message, dict) or set(update) != {"update_id", "message"}
               or type(update.get("update_id")) is not int, "pending update is not a plain message")
        sender, chat = message.get("from") or {}, message.get("chat") or {}
        refuse(message.get("text") != "/start" or sender.get("id") != user_id or sender.get("is_bot") is not False
               or chat.get("id") != user_id or chat.get("type") != "private", "pending update is not the test user's /start")
        refuse(last is not None and update["update_id"] <= last, "pending updates out of order")
        last = update["update_id"]
    if last is not None:
        refuse(api.call("getUpdates", {"offset": last + 1, "limit": 1, "timeout": 0}) != [],
               "updates arrived while draining /start")
    return len(batch)


def preflight_report(api, user_id, drain=False, *, bot_id=None, username=None, budget_s=PREFLIGHT_BUDGET_S - 10,
                     monotonic=time.monotonic):
    """Identity and webhook are validated FIRST. Only a verified dedicated bot with no webhook may have a granted
    /start drained or be probed; otherwise the report is `halted` and nothing is consumed. The whole preflight has one
    budget (`PREFLIGHT_BUDGET_S`, also the host step's timeout): a probe that cannot finish inside it is not started."""
    end = monotonic() + budget_s
    report = {"me": _me(api), "drained": 0, "probes": []}
    hook = _webhook(api)
    report["webhook"] = hook
    me = report["me"]
    if me["id"] is None or me["is_bot"] is not True or (bot_id is not None and me["id"] != bot_id) \
            or (username is not None and me["username"] != username):
        report["halted"] = "identity"
        return report
    if hook["url_empty"] is not True:
        report["halted"] = "webhook"
        return report
    if drain:
        report["drained"] = drain_start(api, user_id)
        report["webhook"] = _webhook(api)      # pending is read AFTER the granted drain
    for _ in range(PROBES):
        if end - monotonic() < PROBE_S + 5:
            report["halted"] = "budget"
            break
        report["probes"].append(_probe(api))
    return report


def postflight_report(api):
    report = {"me": _me(api), "webhook": _webhook(api)}
    report["probes"] = [_probe(api)]
    return report


def evaluate_preflight(report, pins: Pins, deny, grant):
    pins.validate(deny)
    me = report.get("me") or {}
    refuse(me.get("is_bot") is not True or me.get("id") != pins.bot_id or me.get("username") != pins.bot_username,
           "getMe does not match the exact numeric bot id and username pin")
    refuse(me["id"] in deny["bot_ids"], "bot id is on the deny list")
    refuse(not isinstance(grant, dict) or grant.get("consumer_custody") != "exclusive-after-rotation",
           "exclusive consumer custody after token rotation is not attested")
    refuse(report.get("halted") is not None, "preflight halted before completion")
    refuse(report.get("drained") and not grant.get("drain_start"), "a /start drain ran without an owner grant")
    hook = report.get("webhook") or {}
    refuse(hook.get("url_empty") is not True, "a webhook is configured: another consumer exists")
    refuse(hook.get("pending") != 0, "pending updates exist: stale input could be misattributed")
    probes = report.get("probes")
    refuse(probes != ["empty"] * PROBES, "consumer exclusivity UNRESOLVED (conflict, error or update during probes)")
    return {"bot_id": me["id"], "webhook": "none", "pending_updates": 0, "drained": report.get("drained", 0),
            "consumer": "resolved", "probes": len(probes)}


def evaluate_postflight(report, pins: Pins):
    me, hook, probes = report.get("me") or {}, report.get("webhook") or {}, report.get("probes")
    resolved = (me.get("id") == pins.bot_id and hook.get("url_empty") is True and hook.get("pending") == 0
                and probes == ["empty"])
    return {"status": "resolved" if resolved else "unresolved",
            "webhook": "none" if hook.get("url_empty") is True else "present-or-unknown",
            "pending_updates": hook.get("pending"), "probes": probes}


@dataclass(frozen=True)
class RecipientAllowlist:
    """The only chat the dedicated bot may address in this run: the dedicated test user's private chat."""
    user_id: int

    def check(self, chat_id):
        refuse(type(chat_id) is not int or chat_id != self.user_id, "recipient outside the single test-user allowlist")
        return True


APPROVAL_FIELDS = {"owner", "bot", "bot_username", "revision", "host", "profile", "start", "end", "commands"}


def approval_bytes(pins: Pins, candidate, host, window_start, window_end):
    """The exact daily_live approval for this run (profile daily, recipient = test user only, no extra commands)."""
    value = {"owner": pins.user_id, "bot": pins.bot_id, "bot_username": pins.bot_username, "revision": candidate,
             "host": host, "profile": "daily", "start": window_start, "end": window_end, "commands": []}
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def verify_approval(raw, pins: Pins, candidate, host, window_start, window_end):
    """Re-read check before launch: the application's approval names exactly the granted bot and recipient."""
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        raise BotApiRefused("approval.json malformed") from None
    refuse(not isinstance(value, dict) or set(value) != APPROVAL_FIELDS, "approval.json fields differ")
    refuse(value["owner"] != pins.user_id or value["bot"] != pins.bot_id or value["bot_username"] != pins.bot_username,
           "approval.json recipient or bot differs from the granted pins")
    refuse(value["profile"] != "daily" or value["commands"] != [] or value["revision"] != candidate
           or value["host"] != host or value["start"] != window_start or value["end"] != window_end,
           "approval.json scope differs from the granted run")
    RecipientAllowlist(pins.user_id).check(value["owner"])
    return True


def httpx_poster(client):
    """Adapter for httpx.Client(trust_env=False, follow_redirects=False); no retries; status and JSON only."""
    def post(url, body, timeout):
        reply = client.post(url, json=body, timeout=timeout)
        try:
            parsed = reply.json()
        except ValueError:
            parsed = None
        return reply.status_code, parsed
    return post


def main(argv=None):
    """In-container entry point. Prints ONE fixed-shape JSON report; never the token, a URL or exception text."""
    p = argparse.ArgumentParser(prog="botapi")
    p.add_argument("action", choices=("preflight", "postflight"))
    p.add_argument("--key", type=Path, required=True)
    p.add_argument("--bot-id", type=int, required=True)
    p.add_argument("--user-id", type=int, required=True)
    p.add_argument("--drain-start", action="store_true")
    a = p.parse_args(argv)
    try:
        import httpx

        raw = open_private(a.key, expected=a.key, repo=Path("/candidate"), size=TOKEN_SIZE)
        token = parse_bot_token(_ascii(raw, "bot.key"), a.bot_id)
        install_log_redaction(token.value)
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=TIMEOUT_S) as client:
            api = BotApi(httpx_poster(client), token)
            report = (preflight_report(api, a.user_id, a.drain_start, bot_id=a.bot_id, username=BOT_USERNAME)
                      if a.action == "preflight"
                      else postflight_report(api))
    except (BotApiRefused, BotApiUnavailable, CredentialRefused) as exc:
        report = {"error": type(exc).__name__}
    except Exception as exc:
        report = {"error": fixed_error(a.action, exc)}
    print(json.dumps(report, sort_keys=True))
    return 0 if "error" not in report else 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
