"""Bot-side preflight and postflight for the dedicated acceptance bot (NETWORK STEP: never executed offline).

The HTTP poster is injected (`post(url, body, timeout) -> (status, parsed_json)`); offline tests use fakes. The token
appears only inside the URL built here and never in any returned value, exception or log line (see credentials.redact).

Other-consumer design (no single Bot API call proves exclusivity, so three independent layers are required):
 1. The owner rotates the token (BotFather /revoke) when provisioning: every earlier copy is invalid, so no previously
    configured poller/webhook process can authenticate.
 2. getWebhookInfo must report url == "" and pending_update_count == 0 (no webhook consumer, no stale updates that
    could be misattributed to a test turn).
 3. Non-consuming getUpdates probes (no offset, limit 1, timeout 0) must each return ok with an empty result; HTTP 409
    "Conflict" means another long-poll consumer is active -> refuse. During the run the application treats 409 as fatal.
"""
from dataclasses import dataclass
import time

from .credentials import CredentialRefused, Pins, redact, safe_error

API_ORIGIN = "https://api.telegram.org"
PREFLIGHT_METHODS = ("getMe", "getWebhookInfo", "getUpdates")
TIMEOUT_S = 4


class BotApiRefused(CredentialRefused):
    """Bot identity, webhook, pending-update or consumer state is not the approved dedicated state."""


class BotApiUnavailable(Exception):
    """Network/HTTP failure. The message is already redacted."""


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

    def call(self, method, body=None):
        refuse(method not in PREFLIGHT_METHODS, f"method {method} is outside the preflight allowlist")
        url = f"{API_ORIGIN}/bot{self.token.value.reveal()}/{method}"
        self.calls.append(method)
        try:
            status, reply = self.post(url, dict(body or {}), TIMEOUT_S)
        except Exception as exc:  # network adapters put the URL (and so the token) in exception text
            raise BotApiUnavailable(safe_error(exc, self.token.value)) from None
        if status == 409:
            raise BotApiRefused("another getUpdates/webhook consumer is active (HTTP 409)")
        if status != 200 or not isinstance(reply, dict) or reply.get("ok") is not True:
            description = reply.get("description") if isinstance(reply, dict) else None
            raise BotApiUnavailable(redact(f"{method} HTTP {status}: {description}", self.token.value)[:160])
        return reply.get("result")


def preflight(api, pins: Pins, deny, *, probes=3, spacing_s=2.0, sleep=time.sleep):
    """getMe exact numeric id + username pin, no webhook, zero pending updates, no other polling consumer."""
    pins.validate(deny)
    refuse(not 2 <= probes <= 5 or not 0 < spacing_s <= 5, "probe plan out of bounds")
    me = api.call("getMe")
    refuse(not isinstance(me, dict) or me.get("is_bot") is not True or type(me.get("id")) is not int
           or me["id"] != pins.bot_id or me.get("username") != pins.bot_username,
           "getMe does not match the exact numeric bot id and username pin")
    refuse(me["id"] in deny["bot_ids"], "bot id is on the deny list")
    hook = api.call("getWebhookInfo")
    refuse(not isinstance(hook, dict) or hook.get("url") != "", "a webhook is configured: another consumer exists")
    refuse(hook.get("pending_update_count") != 0, "pending updates exist: stale input could be misattributed")
    for n in range(probes):
        if n:
            sleep(spacing_s)
        batch = api.call("getUpdates", {"limit": 1, "timeout": 0})
        refuse(batch != [], "unexpected pending update during the consumer probe")
    return {"bot_id": me["id"], "bot_username": me["username"], "webhook": "none", "pending_updates": 0,
            "consumer_probes": probes, "methods": list(api.calls)}


def postflight(api, pins: Pins, deny, *, sleep=time.sleep):
    """After the application stopped: same bot, still no webhook and no remaining polling consumer."""
    pins.validate(deny)
    me = api.call("getMe")
    refuse(not isinstance(me, dict) or me.get("id") != pins.bot_id, "postflight bot identity differs")
    hook = api.call("getWebhookInfo")
    refuse(not isinstance(hook, dict) or hook.get("url") != "", "a webhook appeared during the run")
    batch = api.call("getUpdates", {"limit": 1, "timeout": 0})
    return {"webhook": "none", "consumer": "none", "unconsumed_updates": len(batch or [])}


@dataclass(frozen=True)
class RecipientAllowlist:
    """The only chat the dedicated bot may address in this run: the dedicated test user's private chat."""
    user_id: int

    def check(self, chat_id):
        refuse(type(chat_id) is not int or chat_id != self.user_id, "recipient outside the single test-user allowlist")
        return True


def httpx_poster(client):
    """Adapter for the reviewed runtime (httpx.Client with trust_env=False, follow_redirects=False, no retries)."""
    def post(url, body, timeout):
        reply = client.post(url, json=body, timeout=timeout)
        try:
            parsed = reply.json()
        except ValueError:
            parsed = None
        return reply.status_code, parsed
    return post
